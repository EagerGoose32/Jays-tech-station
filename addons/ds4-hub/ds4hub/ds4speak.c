// ds4speak: plays sound through a DualShock 4's own speaker over Bluetooth.
//   ds4speak /dev/hidrawN file.sbc [volume 0-79] [ms between the pad's reports, 1-62]
//   ds4speak /dev/hidrawN --led R G B     set the light (handy to check the connection works)
//   ds4speak --selftest
//
// The pad has no Bluetooth audio profile. Sound goes in as raw 0x17 reports full of SBC frames,
// after a 0x11 report has switched the speaker on. Other programs (Steam, AntiMicroX) mute it again
// with their own 0x11 reports, so we repeat ours every few packets. It only touches the volume
// (flags 0xF0), never the light or rumble.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <unistd.h>
#include <fcntl.h>
#include <time.h>

#define OUT11_LEN   78
#define FRAME_LEN   112
#define FRAMES_PKT  4
#define SBC_BYTES   (FRAME_LEN * FRAMES_PKT)
#define AUDIO_PAY   452
#define AUDIO_LEN   (6 + AUDIO_PAY + 4)
#define REENABLE_EVERY 3                 // re-assert speaker enable every N audio packets

static uint8_t talk=0xC4;                // buttons (0x80), checksum (0x40), one report every 4 ms

static uint32_t crc32(uint32_t crc, const uint8_t *b, size_t n){
    crc=~crc; for(size_t i=0;i<n;i++){ crc^=b[i];
        for(int k=0;k<8;k++) crc=(crc&1)?(crc>>1)^0xEDB88320u:(crc>>1);
    } return ~crc;
}
static void put_crc(uint8_t *r,size_t body){ uint32_t c=crc32(0,r,1+body);
    r[1+body]=c&0xFF; r[1+body+1]=(c>>8)&0xFF; r[1+body+2]=(c>>16)&0xFF; r[1+body+3]=(c>>24)&0xFF; }

// flags: 0x01 rumble, 0x02 led, 0x04 flash, 0xF0 = audio volumes. 0xF3 = led+rumble+audio.
static void build_enable(uint8_t *r,uint8_t R,uint8_t G,uint8_t B,uint8_t spk,uint8_t flags){
    memset(r,0,1+OUT11_LEN); r[0]=0xA2; uint8_t *o=r+1;
    o[0]=0x11; o[1]=talk; o[2]=0xA0; o[3]=flags; o[4]=0x04;
    o[8]=R; o[9]=G; o[10]=B;
    o[21]=spk; o[22]=spk; o[23]=0x00; o[24]=spk;
    put_crc(r,OUT11_LEN-4);
}

int main(int argc,char**argv){
    if(argc==2&&!strcmp(argv[1],"--selftest")){
        uint32_t c=crc32(0,(const uint8_t*)"123456789",9);
        printf("crc32 selftest: %08X (want CBF43926) -> %s\n",c,c==0xCBF43926u?"OK":"FAIL");
        return c==0xCBF43926u?0:1;
    }
    if(argc<3){ fprintf(stderr,"usage: %s /dev/hidrawN (--led R G B | file.sbc)\n",argv[0]); return 2; }
    int fd=open(argv[1],O_WRONLY); if(fd<0){perror("open hidraw");return 1;}

    if(!strcmp(argv[2],"--led")){
        uint8_t R=argc>3?atoi(argv[3]):0,G=argc>4?atoi(argv[4]):0,B=argc>5?atoi(argv[5]):255;
        uint8_t rep[1+OUT11_LEN]; build_enable(rep,R,G,B,0x4F,0xF3);
        if(write(fd,rep+1,OUT11_LEN)!=OUT11_LEN){perror("write");close(fd);return 1;}
        printf("sent 0x11 lightbar %d,%d,%d + speaker enabled\n",R,G,B); close(fd); return 0;
    }

    FILE *f=fopen(argv[2],"rb"); if(!f){perror("open sbc");close(fd);return 1;}
    uint8_t en[1+OUT11_LEN];
    int vol=argc>3?atoi(argv[3]):0x4F; if(vol<0)vol=0; if(vol>0x4F)vol=0x4F;
    int ms=argc>4?atoi(argv[4]):4; if(ms>=1&&ms<=62) talk=0xC0|ms;
    build_enable(en,0,0,0,(uint8_t)vol,0xF0);        // AUDIO-ONLY enable (don't touch LED/rumble)
    if(write(fd,en+1,OUT11_LEN)!=OUT11_LEN) perror("write enable");
    usleep(20000);

    uint8_t sbc[AUDIO_PAY]; uint16_t counter=0; size_t pkts=0;
    const long PERIOD_NS=16000000L; struct timespec next; clock_gettime(CLOCK_MONOTONIC,&next);
    const int PRIME=6; int fails=0;
    for(;;){
        memset(sbc,0,sizeof sbc);
        size_t got=fread(sbc,1,SBC_BYTES,f); if(got==0) break;
        uint8_t pkt[1+AUDIO_LEN]; pkt[0]=0xA2; uint8_t *o=pkt+1;
        o[0]=0x17; o[1]=0x40; o[2]=0xA0;
        o[3]=counter&0xFF; o[4]=(counter>>8)&0xFF; o[5]=0x02;
        memcpy(o+6,sbc,AUDIO_PAY); put_crc(pkt,6+AUDIO_PAY);
        if(write(fd,o,AUDIO_LEN)!=AUDIO_LEN){ perror("write audio"); if(++fails>5) break; } else fails=0;
        counter+=FRAMES_PKT; pkts++;
        if(pkts % REENABLE_EVERY == 0 && write(fd,en+1,OUT11_LEN)<0) fails++;  // keep speaker unmuted vs SDL
        if((int)pkts<=PRIME) continue;
        if((int)pkts==PRIME+1) clock_gettime(CLOCK_MONOTONIC,&next);
        next.tv_nsec+=PERIOD_NS;
        while(next.tv_nsec>=1000000000L){next.tv_nsec-=1000000000L;next.tv_sec++;}
        clock_nanosleep(CLOCK_MONOTONIC,TIMER_ABSTIME,&next,NULL);
    }
    printf("streamed %zu packets\n",pkts);
    fclose(f); close(fd); return 0;
}
