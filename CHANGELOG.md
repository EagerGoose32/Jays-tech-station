# What's new

Tech Station's update check reads this file, so the newest version goes on top and matches `VERSION` in `app/techstation.py`.

## 3.91.1
- Fixed: **a worn controller made Tech Station flash from page to page.** A broken D-pad can leak into L2, and L2 switches between Home, Media and Lab, so every twitch was a new page. On the TV's full screen L2 does nothing, so it started when you left it, and switched the TV off too
- L2 and R2 now have to be down for a moment before they count. One that keeps pressing itself, faster than a finger can, is ignored until you connect the controller again, and Tech Station says so
- **L2 and R2 switch tabs** can be switched off: Settings → Controller

## 3.91.0
- **Rewind and fast forward with a stick.** On the TV, flick the controller's right stick to the side for 10 seconds back or ahead, or keep it there and it winds, faster and faster. Let go and it plays from there. Handy if L1 and R1 are worn out
- **Pick which one**: □ → The set → Fast forward with, or in TV setup under The set. Right stick, left stick, or only L1 and R1 like before. With the left stick, the D-pad does the volume during a show
- L1 and R1 still do what they did, and the left stick still gets you around the guide and the menu

## 3.90.0
- **Settings got a makeover.** It was one very long page. Now there are ten sections in a list on the left, where the page list usually is: Look, Home, Tabs & page list, Media & TV, Startup & passwords, Notifications, Controller, Your data, Tools & add-ons, and Updates & about. Pick one and you only see that
- What belongs together sits in a small card, with a line between the settings, and a switch is never far from its name any more, also on a wide screen
- **Every setting is still there**, and yours are kept. Search finds them and opens the right section
- **Back to…** at the top of the list brings you back to the page you came from. On a controller, L1 and R1 go through the sections
- The Update button goes straight to what's new, and there's a **New** mark next to Updates & about when there's a version waiting
- **Tools** is one of the sections, with the add-ons right under what's missing
- It opens faster: it only looks at your tools, folders and versions when you're in that section

## 3.89.0
- **More ways into Settings.** There was only the gear. Now **Settings** is also at the bottom of the page list, where it doesn't scroll away, and under the categories on Home. Or press **Ctrl+,** anywhere
- **The gear lights up** while you're in Settings. Press it again and you're back on the page you came from

## 3.88.0
- **Pick what your headphones are on, from Home.** Headphones that can be on two devices at once have a line of their own now: **Dual connection**, with every device they know. A tick means connected. Press one to connect it, or to let it go. Both places taken? It offers to swap, so your phone makes room for your tablet, say. This PC always stays
- If the one you swap to doesn't answer, the old one is connected again, on the Headphones page too
- It asks before it disconnects something, until it knows that your headphones don't forget the device when you do that
- **Try again** next to the headphones did nothing if a change failed while Tech Station was still talking to them. Now it tries that change again
- For Sennheiser ACCENTUM and MOMENTUM so far, like noise control

## 3.87.0
- **The Mob, on channel 7.** Your Mafia shows and movies together, all day: an episode here, a movie there. It finds them by itself, by what Kodi says they're about, and it knows the famous ones by name. It's there if you have a show like that and at least one more, or six movies
- Did it miss one, or is there one that doesn't belong? **TV setup → Channels → Your lineup → Change…** next to it, and tick what you want. Rather not have it? Switch it off there. They stay on Drama, Movies and Late Night as well
- Today's guide is made again once after this update, so what's on can be something else than before

## 3.86.0
- **Posters play on the TV now**, not in Kodi. Press a movie, an episode or a channel on Home or Media and the TV tab puts it on, full screen, from where you left off. ○ twice and you're back at its poster
- **The guide is one press away from your movie.** △ opens it while the movie goes on in the corner, and you pick a channel like always. Hold △ (Tab on a keyboard) and you're back in your movie, at the second you left it
- **TV guide** is a tile of its own too, at the end of "On TV now"
- **The next episode starts by itself**, and L1 and R1 go to the one before or after
- **Keep watching still works.** The TV writes down how far you are, in a file on this PC, and Tech Station goes by that or by Kodi, whichever is newer. What a channel happens to play still doesn't count. If you open Kodi by itself, it only knows what you watched in Kodi
- **Rather have Kodi?** Settings → Posters play on. Or click right on a poster and pick "Play in Kodi", just that once. It's sharper on a big screen (the TV draws 720 lines), and it has surround sound. Discs, disc images and network folders always go to Kodi

## 3.85.0
- **Look for changes, from the TV.** Under Channels in the TV's own menu and in TV setup. It looks at your drive right away for videos that are new, renamed, deleted or replaced, and descriptions you changed. It says what it found, or why it can't right now: Kodi is playing something, say, or your Privacy page keeps it offline. It still notices by itself too. In TV setup, new shows are in the lists as soon as it's done
- **A better copy under the same name** gets noticed now. If it's longer or shorter than the old one, the TV goes by that when it plans the next day
- It says so when Kodi doesn't know what to do with a new video, with its name, so you know which one to rename
- Fixed: right after it started, or after an update of its own, Kodi can take a while before it answers. Tech Station gave up then, with "Something went wrong". Now it waits

## 3.84.0
- **New titles, mixed in.** What you add to your drive gets on TV the same day, right after what's up next. Would you rather run into it? Switch on **Mix in new titles**, under Channels in the TV's own menu or in TV setup, and it gets on at any time today, in between everything else. Something for kids goes in the part of the day for kids, if your channel has one, and episodes of one show stay in order. It's off until you switch it on, and it counts for what you add after that

## 3.83.1
- **Movies run smoothly on the TV.** Every few seconds the picture stumbled a little, and you saw it best when the camera moved. A movie has 24 pictures a second and your screen changes 60 times, so they stay for 2 and 3 of those in turn, and they kept losing their turn. In a test with a movie that went from 147 times a minute to 8
- **No more freeze shortly after a movie starts**, while the TV works out if the subtitles are on time. That happens in a program of its own now
- The channel's name for the logo isn't looked up every second any more

## 3.83.0
- **Al Jazeera on the news channel**, live and around the clock: the English one, for the Middle East, the US and the rest of the world, and the Arabic one. L1 and R1 go to them, and they're in the TV's own menu and in TV setup. It's their own free stream. The English one has no captions to switch on
- **Local stays local.** You only get Al Jazeera if you pick it, never because News 12 is off the air. And a weather warning for your town goes to a New York station, also when Al Jazeera is the one you watch

## 3.82.1
- **The TV's news says every story once.** The headlines page had the same story over and over, in the words of each newsroom: on 28 December 5 of its 18 headlines were about Cuba, and 4 about one storm. Now it's one of each, and the room goes to other news.
- **The headlines go on where they were.** Every 10 minutes it reads the news again, and if they had reworded the headline you were on, it started over at the first one. What's new comes next now.
- **We interrupt this program:** a big story stays told for as long as the newsrooms go on about it, also when it's worded differently. It used to be allowed back after two days.

## 3.82.0
- **We interrupt this program.** When there's a dangerous warning for your town, your show stops, the TV counts down from 10 and goes to the live news. ✕ goes right away and ○ stays. On the news ○ brings you back, to the second your show stopped. Don't touch anything for 10 minutes, and it goes back by itself
- **Weather warnings** come from the National Weather Service, for within a few miles of your town (US only). Tornadoes, flash floods, blizzards and the like cut in. Slower ones, like a river that's rising, are a note on the screen. The same kind counts once a day, and at night only the worst cut in
- **Big stories**: when at least 4 national newsrooms have the same thing, or 2 from around New York and it's serious. That's a note, unless you want those to cut in too. No more than 2 a day
- **It's off until you switch it on**, in **TV setup → We interrupt this program**, for each of the two. It needs live news to be on, because that's where it goes. The TV's own menu has both under Channels. **Try it** in TV setup shows you the whole thing
- It's not an alarm. It can be late, or miss one: keep the alerts on your phone on

## 3.81.0
- **The TV's settings fold up now**, on the set and on a full screen: Subtitles, Picture, Sound, Channels and The set. ✕ unfolds one right there, ○ folds it again, and opening one closes the other. Folded, each says what it's on, and ◀ ▶ still change that without opening it
- **All the buttons are at the bottom of that menu**, always in the same place, and grey when they do nothing on the row you're on. On a keyboard, Page Down goes to the next list
- **A lot more fits in there**: live news, the weather channel, holidays and what's in the news, the order of your channels and which ones there are, and under **More** which subtitles you'd rather have. What goes online says so before you switch it on. Other channels start counting when you close the menu, so nothing jumps while you're choosing
- **TV setup folds the same way**, instead of three long tabs: nine lists, each with what it's on now next to it. What a setting does is said at the bottom, for the one you're on, and not under all of them at once. What goes online is always there to read. The TV's menu opens it at the list you were in

## 3.80.0
- **Headlines with news radio on the news channel**: the top stories, one after the other, from around here and the rest of the world, with NPR or WNYC live under them. They come from NPR, PBS News, FOX 5 New York, Gothamist and NJ Spotlight News. L1 and R1 flip through them
- **Switch while you watch**: hold L1 or R1, press H, or pick **Watch** in the TV's own menu. TV setup has it too. The headlines are a lot lighter: about 40 MB an hour, and next to no work for your PC
- **It says so when your VPN is in the way.** Stations often refuse a VPN, and that was static without a word. Now you get the headlines and the radio, with the reason above them. Pause your VPN, and the picture comes back by itself
- **No more long static**: it asks all stations at once if they really send something, so when none of them does you know within 10 seconds. The headlines also come on if they're all off the air, and it keeps looking for a picture meanwhile

## 3.79.0
- **Live local news on the TV**, on channel 3: a real broadcast, around the clock. News 12 New York, FOX 5 New York or CBS News New York, for New York, New Jersey and Connecticut. L1 and R1 go from one to the other, and it's in the guide and the TV's own menu too
- Is a station off the air? Then you get the next one. Nobody there at all, and it keeps trying by itself
- **Subtitles work on it**: they're the station's own live captions, with your size and look. Pause works too, and after more than half a minute you're back at live
- **Live somewhere else?** Put in the address of any free live stream. That's in **TV setup → Channels → Live news**, and there's a button for ABC 7 New York there, which only plays in your browser
- **It's off until you switch it on**, because it plays from the internet: 1 to 2 GB an hour, and the station sees your IP address. It's on the Privacy page, and if you go online only with your VPN, it stops when that stops

## 3.78.0
- **The TV tells you when it's going to rain or snow**, on any channel: "Snow around 3 PM, until around 10 PM", with a little chime. Rain drips down, snow rings like small bells. Once when it's in the forecast for the next 12 hours, and once more shortly before it starts
- It waits until you're done with the guide or the menu, and it stays quiet when the sound is muted, on pause, or while the sleep timer turns the sound down. At night the chime is softer
- **TV setup → Channels → Weather channel** has it with the chime, with no sound, or off, and **Try it** shows you one. It's in the TV's own menu too, under The set
- It needs the weather at the top of Home to be on. For this the forecast is asked for while the TV is on, about twice an hour, and that's on the Privacy page. It isn't a storm warning: keep the alerts on your phone on

## 3.77.0
- **A weather channel on the TV**, on channel 2, the way local weather looked on TV around 2005: right now, the next hours, the towns around you, the next 7 days, and the sun and the moon. Pages glide into each other, and the time, the temperature and the song stay along the bottom
- **With jazz.** Twelve songs by Kevin MacLeod come with it. Or play your own: **TV setup → Channels → Weather channel → Choose a folder…**, mixed with those or instead of them. They're only played, never copied or changed. The TV's own menu has Music under Sound too
- L1 and R1 are the page before and the next one, hold R1 for another song, and ✕ keeps a page there. After 11 PM it's darker and softer
- It's there if the weather at the top of Home is on, because it's the same weather, from MET Norway. The channel also asks them for a few bigger towns around you, only while it's on. That's on the Privacy page too
- Pages stand still between two of them, so it's a lot less work for your PC than a show

## 3.76.0
- **You say what's on every TV channel**, also the ones that made themselves: Cartoons, Comedy, Drama, Movies, Late Night, a network, or one show all day. **TV setup → Channels → Your lineup**, and **Change…** next to the channel. Tick what belongs on it, any show or movie you have, and untick what doesn't
- **Down to the seasons.** Only the first five of a show? Press "All 13 seasons" next to it and untick the rest
- Something new that fits still gets on by itself. Switch that off, and it's only what you ticked. **Back to how it was** undoes all of it
- **What you're watching goes on** when you change its channel, as long as it still belongs there. What comes after it is new right away. That goes for channels you made yourself too: those used to start the whole day over

## 3.75.0
- **Kali's tools by category.** **Settings → Tools → Find Kali Linux tools** shows what there is before you type anything: Wi-Fi & Bluetooth, Network, Websites, Passwords, Forensics and more. Open one, and what Linux Mint has too comes first, with an **Install** button. Below that are the ones from their maker, with **Get it** for the site. Typing narrows the same list down
- Nmap, Wireshark, John the Ripper and the others Tech Station knew already are in there too, because Kali has them as well
- **Your own list folds up too**, by category. Next to each name it says how many you have, what's missing and what has an update. Pick "Updates waiting" or "Not installed", and what fits opens by itself
- Every tool takes two lines instead of three

## 3.74.0
- **The TV's own menu has categories now**: Subtitles, Picture, Sound and The set. ◀ ▶ still changes the main thing of each without going in, ✕ opens it, ○ goes back, and L1 and R1 go from one to the next. With the mouse: click a row to open it, and its arrows to change it
- **How the picture looks**: Standard, Movie, Cartoon, Night, or a worn-out tube with colors that run. With sliders for brightness, contrast, color and warmth. While you move one, the menu becomes a bar at the bottom, so you see what you do. Each look keeps its own sliders, and a channel can have a picture of its own
- **How it sounds**: clear voices, or late night, where the loud parts stay down and the quiet ones come up. Bass and treble. And lip sync, kept for each pair of speakers or headphones, because Bluetooth is later than a cable
- **The light behind a laptop's own screen**, if the TV is on that one. It goes back to what it was when you leave the TV, also after a crash. Not for a screen on a cable: there, brightness changes the picture
- The size and look of the subtitles, the light in the room, the logo and the sounds of the set are in that menu too. All of it is also in **TV setup**
- One ○ too many after closing the menu doesn't leave the full screen any more

## 3.73.0
- **The TV picks on purpose now.** Every subject in the news has episodes and movies picked by hand, and those go first. AI in the news gets machines that turn on people, like The Twilight Zone's *A Thing About Machines*, also when the description never says "robot". After that comes what has it in its title, and then in its description
- **The last 30 days of news count**, not just today and yesterday. What's new, or in there again and again, goes first, and the guide says how long ago it was: "In the news: AI, 12 days ago". Your own **Play this when…** rules look 30 days back too, and still count each day of news once
- **Hardly any false alarms.** Every rule was checked against all of Wikipedia's news of 2026, 7,543 stories. "Hackers" doesn't fall for somebody who's hacked to death, "Floods" for a landslide election win, "A robbery" for one in 1992, or "Somebody quits" for a leader who was thrown out years ago. And big protests, cyberattacks and small elections that it missed count now
- An actor in the news has to be an actor: a football player with the same name doesn't get a movie on. Nobody who's in the news for a crime does either, and it's one person a day, so there's room for the rest
- New to pick from: Cuba. New by itself: hackers, robberies, football, takeovers and Cuba
- No internet? It goes by the news it has. And it asks Wikipedia for less: after the first time only for the days that can still change
- Coups are in the list, but there were only two in 2026 that count, and it says so
- Late at night two of these on one channel could keep pushing each other off, every half hour

## 3.72.2
- An update could leave the hidden Kodi running that keeps your library in step with your drive. Then new episodes didn't show up any more, and a movie could say "Kodi is open, but it doesn't answer". Tech Station closes a leftover one by itself now, and never the Kodi you opened

## 3.72.1
- **Quieter fans while the TV is on**, on laptops with two graphics chips. The TV had the big NVIDIA card unpack the video, so it stayed awake as long as a show was on. Now the small one in the processor does it, and the big one only helps if that can't

## 3.72.0
- **Say what the TV may pick for.** Under your own list in **Play this when…** there's a switch for everything it finds something for by itself: actors and directors in the news, 19 subjects like space, weed or surveillance, and each holiday. With how many of yours fit

## 3.71.0
- **Play this when…** Pick any episode or movie you have, and what has to happen, and it gets on TV that day. In **TV setup → Channels**, or in Settings
- 33 things to wait for in the news: rockets, hackers, a heist, somebody in power who quits, the military-industrial complex and more. Each one says how often it was in the news in 2026, and only what's there about once a month or more made the list. Or pick a holiday
- You say around what time, and how often at most, because some things are in the news every day. "Any episode" of a show works too
- What you picked goes first, and gets on even if that show isn't on any of your channels
- A.J.'s episode of The Sopranos is in that list now, so you can change it or take it out
- What goes with a holiday or the news by itself is only picked from what's on your channels. Before, it could pick something that had nowhere to go, and then nothing happened
- News about Iraq and the cartels works now. It hardly ever did

## 3.70.1
- A.J.'s episode of The Sopranos is also on when there's news about Americans bombing Iran, not only when they're on the ground there. News about strikes that stop, or that somebody only talks about, doesn't count

## 3.70.0
- **The TV knows what day it is.** Christmas episodes at Christmas, Halloween ones in the last week of October, and something for days like Thanksgiving, the 4th of July, 4/20 and Friday the 13th. All from your own shows and movies, on a channel they belong on, in the evening. On the day itself it's up to three things, and New Year has a Twilight Zone marathon if you have that
- **And what's in the news**, if you switch it on. An actor or director who's in the news gets something of theirs on, and so do space, elections, a heat wave and more. Not for news where people died, unless what goes with it is serious too
- **A.J. saw it coming.** If you have The Sopranos: on a day with news about American troops on the ground in Iran, "The Second Coming" is on
- The guide says **TODAY** next to it, and why: "For Christmas", "In the news: Clint Eastwood". What's on now and what's up next never change for it
- **TV setup → Channels → Special days** has a switch for both. The news comes from Wikipedia, the same pages for everyone, so nobody hears what you have. It's on the Privacy page too, and off until you switch it on

## 3.69.0
- **Make your own TV channels.** **Settings → TV channels of your own**, or **TV setup → Channels → Make a channel**. Give it rules: genre, movie or show, cartoon or live action, who it's made for, year, length, network or studio, watched or not, the fans' rating, how new it is on your drive, words in the title or description, or one title. It says right away what that puts on it
- **And your own variables**, for what Kodi can't know, like a mood or who you watch it with. Say what it can be (chill, loud, weird), tick which shows and movies are what, and use it in your rules. With numbers as values you can say "at least"
- **Channels have habits.** The same part of the day has the same kind of thing every day: sci-fi cartoons at 8, horror movies at midnight. The same genre and the same style, so kids' cartoons and those for grown-ups don't mix. The guide says which. If a channel has too many kinds for one day, the weekend gets its own
- **Shows go on the next day** with the next episode, instead of somewhere at random. The same movie isn't on Movies and Late Night at the same time any more
- **The picture lights the room.** The wall and the set catch its colors, slowly, so a scene that flashes doesn't flash the wall. Can also be next to old shows on a full screen (off until you switch it on)
- **A proper goodnight.** Hold ○ (Q on a keyboard) and it's off, from anywhere. The picture shrinks to a line and the glass glows a moment. On a full screen it goes off right there and stays black until you press something: before, it jumped to the small set first
- **The sleep timer lets you sleep.** It doesn't ask if you're still watching any more, the sound goes down bit by bit in the last 3 minutes, and changing the volume doesn't cancel it
- **It sounds like one**: a click and a hum when it goes on, a click and a crackle when it goes off, and softer static that doesn't stop when you flip fast. In **TV setup → Sound & picture** you can switch the clicks off, and make shows sound like they come from a TV's own speaker
- Today's guide is made again once, because of all this

## 3.68.0
- **The TV lines subtitles up by itself.** It listens when people talk, and moves the subtitles if they come too early or too late, up to half a minute. That starts after 8 seconds of an episode, takes a few seconds more, and happens once: it remembers
- **It'd rather do nothing than guess.** Subtitles of another episode, or made for another cut, stay where they are. If you moved them yourself, it never touches them. Your files stay as they are too, and all of it happens on your PC
- Do it now, for what's on: □ → **Line them up with the voices**, or **TV setup → Subtitles → Line them up**. The switch for doing it by itself is in TV setup too
- **Put them inside the video** takes that timing along

## 3.67.1
- **Subtitles a tiny bit late?** Their timing moves in steps of 0.1 second now. It was half a second, which is too much for that. On the TV: □ → **Subtitle timing**, ◀ for sooner and ▶ for later, and hold it to go on. **TV setup → Subtitles** has 0.1 and 0.5 next to each other

## 3.67.0
- **Every outside tool in one place: Settings → Tools.** Everything Tech Station uses, from Kodi and FFmpeg to ADB, Ventoy and the driver bits, with what it's for, which version you have, and buttons to install, update, reinstall, open or remove it. The Security tools page moved in there too, so it's gone from the Security category
- **Update all** does everything with a newer version in one go, with one password. **Install what's missing** does the same for things Tech Station needs and can't find
- **Check for updates** really asks now. Before, it only showed what your PC already knew. It also checks Flathub apps, Ventoy and the wallet's library, and goes by what you picked on the Privacy page
- **Find Kali Linux tools**: search over 240 of them by name or by what they do. If Linux Mint has it too, it installs from here. If not, like Maltego, you get the maker's site. Kali's own software source is never added, because that breaks Mint
- **Kali tools you have** are listed with their updates. Got Maltego from its own site? It compares yours with the version Kali has now
- Phishing kits, exploit frameworks, login guessers and the like still can't be installed from here. But if you have one already, like Metasploit or Hydra, it shows up and you can update or remove it
- Installing or updating never removes another program to get its way, and removing one stops if something else needs it. If it doesn't work out, it says why in plain words
- Settings has two tabs now, General and Tools, and add-ons you have got a Reinstall button

## 3.66.0
- **See what your last 3 updates changed**, in **Settings → Updates**. The newest is open, and the two before it fold out. They come from your own PC, so it works without internet and asks GitHub nothing
- What's new in a version you don't have yet shows its bold words as bold there, and no longer has stars around them

## 3.65.0
- **Kodi's library keeps itself up to date.** Put something new on your drive, rename it, delete it, or change a description (.nfo), and about half a minute after the drive goes quiet Kodi knows. Home, Media and the TV guide follow. A drive you plug in gets looked at too. You don't see any of it: a Kodi without a window or sound does the work, and closes again. If you start a movie meanwhile, it gets out of the way
- **What it's about.** Descriptions from Kodi's library: next to the heading on Home and Media for the poster you're on, in a show for each episode, and in the TV guide for what you're looking at there
- **New things are on TV the same day.** They come right after what's up next on their channel, with NEW in the guide for a few days. What's on stays on. If it's a lot at once, the first three go first and the rest take their turn
- Rename a video and you keep your place in it. Kodi itself takes it for another one, and leaves the old one on your list
- It's careful: a drive that's unplugged or can't be read is never taken for deleted videos, and if a big part is gone at once it leaves Kodi's list alone
- New titles get looked up online by Kodi, at the site you chose there. It goes by what you picked on the Privacy page ("only while my VPN is on", "never"). The switch is **Settings → Keep Kodi up to date**, with a button to look now
- **Kodi comes with Tech Station now**: the installer gets it if you don't have it. One you have stays as it is. If it's missing, Home says so, with a button
- If Kodi is open but doesn't answer, starting a movie says so, instead of opening a second Kodi

## 3.64.0
- **The TV tells you its buttons.** Once the first show plays, there's a strip along the bottom of the screen: pause, guide, menu, channel, volume, off. On a full screen too, and with the names of your controller, or the keys if you don't use one. It's gone after a few seconds, or when you press something, and the subtitles make room for it
- It only does that the first 3 times you switch the TV on. Want to see it again? □ (O on the keyboard) → **Show the controls**

## 3.63.0
- **The guide says what's playing, whatever you're looking at in it.** Between the picture and the channels there's a strip with the channel, the show, which episode, when it's on and how far it is. If you skipped or wound, it's how far in you are, and it says so if it's on pause
- **More about the show you're on in the guide**: which channel that is, and how long it still takes ("12 min left") or how long until it starts ("in 35 min")

## 3.62.1
- Fixed: **subtitles were off by twice as much after "Put them inside the video"**, if you'd moved their timing. The timing went inside, and was then added once more the next time you watched it
- Fixed: **clicking on a reminder did nothing.** The mouse works on it now, on GO THERE and on NO THANKS
- Fixed: clicking a show in the guide twice, fast, also switched the full screen on or off
- Fixed: if you say yes to a reminder a few seconds early, you get that show, and not the end of the one before it
- Fixed: what's on now in the guide, on the channel you're on, did nothing if you'd skipped to another show. Now you're live again
- Fixed: switching the TV on before your library was read said there were no channels, and the first time it stayed that way. Now there's static until it's read
- Fixed: "All channels are off" and "There are no channels yet" turned into "There's nothing on that channel" after a few seconds
- Fixed: the sleep timer's "Still watching?" was hidden behind the guide and the menu, and "any button" didn't count for the mouse and some keys
- Fixed: subtitles on, in the menu, gave an error if nothing was playing and missing ones may come from the internet
- **Less work for your PC**: with the logo in the corner, the whole day's guide was looked up again for every picture. Now that's once a second at most
- TV setup shows how far it is with putting subtitles inside a video, also if you close it and open it again

## 3.62.0
- **The TV has its own menu.** □ (O on the keyboard, or MENU on the set) puts it on the TV's screen, over what's on: subtitles and which ones, their timing, the sound track, the shape of the picture, the sleep timer, start from the beginning. You see and hear what you change right away
- **In the guide you can go to any show, not only to a channel.** ◀ and ▶ go from show to show. On one that comes later, ✕ plays it now and □ reminds you when it starts: on the TV if it's on, with a notification if it isn't. Long titles get two lines, and what's on now is a bit lighter
- **✕ is pause now, and △ is the guide.** It says so once. Hold △ for the last channel. On the keyboard nothing moved: Enter or G is the guide, Space is pause. □ was the info, and that's at the top of the menu now (I on the keyboard still shows it on its own)
- **The mouse works on the TV's screen**: click a show in the guide to go there, and again to watch it. The set has a GUIDE button, and the cable box has a real one for pause
- **TV setup has three tabs**: Channels, Subtitles, and Sound & picture. L1 and R1 switch them. The long list with one show per channel is folded up
- In a narrow window the TV's speakers get slimmer, so the picture stays bigger. On a big window the picture and its letters are as sharp as on a full screen

## 3.61.0
- **Put your TV channels in the order you want.** In **TV setup → Channels**, "Your lineup" has every channel that's on, with ▲ and ▼. Move one and it trades numbers with the one next to it. The TV, the guide and Home all go by it
- What's on moves along with the channel, and what you're watching just goes on. "Put them all back" gives every channel its old number
- A logo of your own that's called after a number, like 4.png, stays with that number. Call it after the channel's name and it moves along

## 3.60.0
- **The TV finds missing subtitles by itself.** Switch on "Get missing ones from the internet" in **TV setup → Subtitles**. If an episode has none, it looks them up after a few seconds and puts them next to the video, so Kodi and other players have them too. It checks that they're for the same episode and that they fit how long it is, and it never writes over a file you have
- Not the right ones? "Try others from the internet" in TV setup
- **Put them inside the video**, if you'd rather have one file (.mkv only): the button is next to it. Picture, sound, chapters and everything else are copied as they are, and the new file is compared with the old one before it takes its place. Timing you changed goes along
- It asks Gestdown, which needs no account and has shows only, so no movies. It's off until you switch it on, it's on the Privacy page, and it does what you chose there ("only while my VPN is on", "never")
- Fixed: some of the logos the TV draws itself had a line running through them

## 3.59.0
- **Pause the TV.** Hold ✕, and tap it to go on. On the keyboard that's Space (Enter and G open the guide), and with the mouse it's the digits on the cable box. You can rewind and fast forward while it's on pause
- After 5 minutes on pause the picture goes dark and your screen may switch off, so nothing burns in
- **Every channel has its logo in the corner**, see-through, like they had. It moves out of the way of the subtitles, and it's gone while the TV shows something itself
- **Your own logos**: in **TV setup → Picture**, "Open the folder" is where they go, called after the channel's number or its name, like 4.png. Without one, a channel with one show uses that show's logo from Kodi, if it has it, and the others get one with their number. There's a switch to turn them off
- ✕ opens the guide when you let go of it now, or it couldn't tell a tap from a hold
- Fixed: a long line of button hints could make the window wider

## 3.58.0
- **Skip a show on the TV.** R1 is the next one on that channel, a few times skips a few. L1 goes to the beginning, and from there to the one before, like on a CD player
- **Rewind and fast forward**: hold L1 or R1, and let go where you want to be. The longer you hold it, the faster it goes, with stripes over the picture like a VCR had (not with "less movement" on). At the end of a show it goes on to the next one
- The cable box has buttons for it. A click on rewind or fast forward is 10 seconds, holding it winds. On the keyboard: J and L are 10 seconds back and ahead, N is the next show, P the one before
- After that you're not in step with the guide any more, so the info shows how far in you are. Flip to another channel and back, and you're live again
- L1 and R1 used to change the channel, the same as up and down. In the guide they still go a page at a time
- Fixed: Page Up and Page Down were the wrong way round in the guide

## 3.57.0
- Fixed: **the TV and its guide didn't fill a full screen.** They were drawn in the shape of the old TV there too, so a widescreen show had black on all four sides. Now it takes the whole screen, and it's sharper. Shows made for a square TV still have black next to them: **TV setup → Picture**, or Z on the keyboard, zooms in or stretches them
- **Your own subtitle files on the TV.** In **TV setup**, "Choose a file…" takes any .srt, .ass and the like for what's on, and it's kept for that movie or episode. Too early or too late? − and + move them
- **Pick which subtitles you get**: those in the video, the files next to it or in a folder called Subs, or whatever fits best. In your language, and with sounds like [DOOR CREAKS] if you want those. Bigger ones and yellow ones too
- Channels you watch in Kodi use the same subtitles, also the file you chose. Before, that was up to Kodi. Their size, look and timing still are
- **Easier to see and use**, a new card in Settings: strong contrast, and less movement and flicker (that also turns the TV's static into a still screen). Text size moved there
- **Screen readers** know what every switch, list and slider is called. They used to say "switch" and nothing else. They also hear what's on when you change the channel
- The clocks on the TV, in its guide and with the lights dimmed say AM or PM
- You can see where you are when you get around with the Tab key
- White on cyan, green, orange, purple and pink is easier to read: those colors are a bit darker behind letters

## 3.56.6
- Fixed: **Wi-Fi Hub and Phone Keys could lose all their settings after one failed read**, and Phone Keys made a new PIN, so your phone couldn't connect any more. If their settings can't be read now, they're left alone, and the receiver keeps trying
- A damaged settings file is kept next to the new one
- Fixed: what you changed in Wi-Fi Hub while it was swapping adapters was put back when the swap was done

## 3.56.5
- Fixed: **your settings could all be wiped by one failed read.** If the settings file couldn't be read for a moment, the next thing you changed was saved over everything else. Now the file is left alone, and Tech Station goes on with the settings it already knew. What you change meanwhile is saved once the file can be read again, if you don't quit before that
- **A damaged settings file is kept**, next to the new one, instead of being written over. You get a notification when something's wrong with your settings
- Fixed: **updating could do the same**, and with a full drive it could leave the settings file cut off. It also left the file readable for other users of the PC until the next change
- Two resets on one day each keep their own copy of the old settings. Before, the second one replaced the first
- Saving a copy of your settings no longer gives you an empty one when they can't be read

## 3.56.4
- Fixed: **"Sync to stick" could delete every ISO on your toolkit stick.** With "Also delete ISOs from the stick that aren't in the library" ticked and your ISO folder missing (its drive unplugged, say), everything looked like it wasn't in the library. If the folder is missing or empty, nothing is changed now, and it says why
- **It asks before it deletes**, with the names. New ISOs are copied first, so if a copy fails, nothing is deleted
- Fixed: one ISO that couldn't be read hid the ones after it, and those could be deleted from the stick too
- The Toolkit stick page also opens when your ISO folder is on a drive that's unplugged

## 3.56.3
- Fixed: **saving a wallet with a name you already used replaced the old one.** Also when you left the name empty twice, or the names only differed in a / or a dot. Now both stay, and the new one becomes "wallet 2"
- Fixed: **`uninstall.sh --all` deleted your saved wallets** without a word. They stay now, and it says where they are
- Deleting a wallet says which one it's about to delete, and if saving goes wrong it tells you

## 3.56.2
- Fixed: **the diagnostics stick said BitLocker was "off" when it couldn't tell.** That happened when Windows gave no answer, on a locked drive, and when a live Linux couldn't see the PC's drive at all. Now it says **couldn't tell: check by hand**, in the report, in Toolkit stick and at the top of the job
- A drive that's encrypted with the lock paused (or not finished) isn't "off" any more either, because it can lock itself again
- Reports you already have are read the new way too. To get the new check on your stick, press **Update the kit on the stick**

## 3.56.1
- Fixed: **going back to All jobs could undo what you'd just attached.** With a job open on the Jobs page, a diagnostics report from Repair kit or a list from Move files was replaced by the older copy, and so was the BitLocker warning. A job only saves what you changed now, and it shows what was added when you come back to it
- Fixed: **a check-in without a customer name disappeared** when you went back to All jobs. It's kept as "No customer", and you can add the name later. The printed papers still need one
- Fixed: **New customer added the same person again on every save**
- What you're typing in a job is also saved when you open another one or quit. If saving doesn't work, the job stays open and says why

## 3.56.0
- **A Drama channel, on 6.** Everything your Kodi library calls drama or crime, one episode of each in turn: The Sopranos, The Wire and the like. Shows that are a comedy too stay on Comedy. You do land in the middle of a story, so if you're still going to watch one of them, switch it off in **TV setup**

## 3.55.0
- **Your own TV channels.** In **TV setup** you can add one for a network, with everything it aired (Cartoon Network, FOX, whatever is in your Kodi library), or for any show. Networks get a number from 20, shows from 40, and they keep it
- Every channel can be switched off, also Cartoons, Comedy, Movies, Late Night and the ones your biggest shows get by themselves. What's on the other channels doesn't change
- Dramas are on the channels you add. On the ones that are there by themselves they still aren't. Shockumentaries aren't on any

## 3.54.1
- Fixed: **a backup could say "Backed up" when the drive had filled up halfway.** Same when the drive switched to read-only or dropped out. Now it says what went wrong, and "Last backup" stays at the last one that really finished
- **A backup that didn't finish cleans up after itself.** What it had copied stayed behind on the drive, hidden, and could leave too little room for the next one
- One file that can't be read still doesn't stop the rest. But if your own drive has read errors, it says so, and keeps all your old versions
- Removing old versions no longer freezes the window

## 3.54.0
- **The TV speaks English now, also when a file starts with another language.** It took whatever the file calls its default. It skips commentary, and it's the same for channels you watch in Kodi. If there's no English in it you get the original, and on the TV tab the English subtitles that come with it, also if you have them off
- **TV setup**: pick another language, or whatever the file says. If a file has its tracks mixed up, pick the right one there while it's on, and it's kept for that file. It's the new **Setup** button on the set, holding □ in the guide, O on a keyboard, or **Settings → TV setup**

## 3.53.2
- Fixed: **L2 or R2 switched the TV off when it was on the full screen.** They went to the next tab, and the TV goes off when you leave it. On the full screen they do nothing now while the TV is on. OPTIONS or ○ leaves the full screen, and there they switch tabs like everywhere else

## 3.53.1
- **No shockumentaries on the TV channels any more.** Movies in a folder called that (or shock docs, Mondo, snuff, however you spell it) and the well-known series stay off Late Night, Movies and every other channel. Nothing happens to the files, and they're still with your movies in Tech Station and in Kodi

## 3.53.0
- **Subtitles on the TV, on from the start.** Hold △ to switch them off or on, or press S, or the new **Subtitles** button on the set. It remembers. If something has none, it says so when you switch them on
- It finds more of them, and the right ones: also those that don't say their language, and `Movie.English.srt` next to the movie. The full ones go before "forced" ones, which only have the foreign bits
- △ goes back to the last channel when you let go of it now, because holding it is something else

## 3.52.1
- Fixed: **on some PCs the TV only had sound on channels in mono,** and the static. Stereo and surround were silent there. Everything goes out as plain stereo now, by another way that does work

## 3.52.0
- **A TV tab, with a TV from around 2003 in it.** It plays your channels in its own tube, without Kodi: static when you flip, big green letters, a cable box with the channel on it. Shows from back then fill the screen, movies get their black bars. It's next to Media, and shows up by itself if you have a Kodi library
- **The controller is the remote.** Up and down (or L1 and R1) flip channels, left and right are the volume, △ goes back to the last channel. □ says what this is, and holding it starts it from the beginning. ○ twice switches it off
- **The guide**, on ✕: every channel, half an hour next to half an hour, with the picture still on in the corner. ◀ ▶ looks ahead. The **sleep timer** and **closed captions** are in there too
- **OPTIONS, F11 or a double click: only the tube,** on the whole screen
- One show isn't twice as loud as the next any more, and it asks if you're still there before it switches itself off
- With a keyboard: the arrows, Page Up and Page Down, the number of a channel, G, I, R, M, C, Tab, Enter and Esc
- Watching here never changes how far you are in a show

## 3.51.0
- **Ask: Claude, right in here.** A new tab next to the Lab. Ask about your PC, an error, or anything else, and the answer comes in while you watch, with a **Copy** button on every command. It remembers the chat until you press **New chat** or close Tech Station
- **It runs Claude Code, Anthropic's own program**, which you install and sign in to yourself (a paid Claude plan, or a Console account that pays by use). The tab shows you how. It appears by itself once you have it, or switch it on in **Settings → Home & page list**
- **It can talk and search the web, nothing else.** It can't open your files, run commands or change settings. What it knows about this PC is what you attach: your specs, what went wrong lately, the Bluetooth log or your sound setup. **See what goes along** shows exactly that first, without your user name, this PC's name and addresses
- It tells you when your plan's limit is used up and answers start costing extra
- **Privacy → Going online** counts for it too: set to Never, or waiting for your VPN, it doesn't start

## 3.50.0
- **TV channels, made of your own shows and movies.** Cartoons, Comedy, Movies, Late Night, and a channel of their own for your biggest shows. Something is always on, so you land in the middle of an episode, like it used to be. They're under **On TV now**, on Home and on the Media tab: the poster of what's on, the channel's number, and how far it is
- **Flip channels while you watch**: up and down, L1 and R1, or Page Up and Page Down. △ goes back to the last channel, □ starts this one from the beginning, OPTIONS says what's on, and ○ switches the TV off. Those buttons only do that while the TV is on; after it Kodi has its own again
- **It doesn't touch where you are in a show.** Zapping past an episode isn't watching it. Want to really watch what's on? Press □ on its tile, and it plays from the start like any other episode
- Every day has another program, and it stays the same all day. Channels come from the genres in your Kodi library. Dramas aren't on, because an episode from halfway would tell you too much
- Fell asleep? After five hours without a button, the TV goes off when what's on is over

## 3.48.1
- Fixed: **the Lab could make Bluetooth sound stutter, also while Tech Station was minimized.** It scanned for Wi-Fi every minute for as long as the Lab was the open page, and in many laptops Wi-Fi and Bluetooth are one card. Now it only scans by itself while you're really looking at it, and with Bluetooth headphones or a speaker connected only when you press **Scan**
- **DS4 Hub: a DualShock 4 makes room for your headphones.** With both on the same Bluetooth adapter, the controller reports about 80 times a second instead of 250, and light effects send fewer messages. Without the headphones it goes back to full speed
- Fixed: stopping a Bluetooth search right after starting it could leave it running until you quit Tech Station, and that makes sound stutter too

## 3.48.0
- **The Lab shows the Wi-Fi around you.** At the top: the network you're on, with its strength going up and down live, its band and channel. Under it the other networks in range, strongest first, with a bar in the color of the signal, and a note if one has no password. It scans by itself when you open the Lab and every minute while you're there, or press **Scan**

## 3.47.1
- **If a USB adapter's Bluetooth goes off by itself, it comes back.** On some adapters that happens the moment a controller switches off, and nothing in Linux switched it on again. Wi-Fi Hub's watcher does now, within about 10 seconds. If it keeps happening it stops trying and tells you. A radio you switched off yourself stays off. What makes the adapter do this isn't known yet: each time goes in `~/.cache/wifi-hub/watch.log`, with what was connected
- Fixed: **"Both on" said it worked while one of the radios was still off.** It only looked if the radio was blocked, not if it was on. Now it switches it on, checks, and says so if it doesn't work. Then the other radio stays on too, so you're not left without Bluetooth
- Fixed: **with two Bluetooth adapters, DS4 Hub's "turn the controller off" could ask the wrong one,** and the controller stayed on. It asks the one the controller is on now

## 3.47.0
- **Faster, most of all with a controller.** What you press comes first now: it used to wait until the page was done drawing, sometimes for a good part of a second. The glow in the room is worked out once instead of over and over, and play, shuffle and loop answer right away
- Fixed: **Fooyin's Random and Repeat album looked like off.** Fooyin doesn't tell other programs about those two. Tech Station now works it out from the changes it sees and from Fooyin's own settings file. One thing it can't see right away: going from Shuffle straight to Random *inside Fooyin* can take up to five minutes to show. The button gets a thin edge while it isn't sure
- With Fooyin 0.13 or newer, loop has a fourth stop, **this album**, and **Shuffle options** lets you pick what the shuffle button does: by song, by album or random
- Fixed: **a shuffle of your own played from A to Z in Fooyin.** It sorts loose files by name, so it gets them as a playlist now. Albums too
- Fixed: “Shuffle these” switched off shuffle in every player that was open, not only in yours
- Fixed: hearts, stars and covers didn't work right for song files with two spaces in their name
- Fixed: one player with a broken address could make all of Now playing disappear
- Fixed: when a movie starts, one player that doesn't listen no longer keeps the others playing

## 3.46.1
- Fixed: **the Wi-Fi page said your Bluetooth was off and nothing was paired, with your headphones playing.** The tool it asked gives up as soon as anything nearby broadcasts a certain kind of message, and many things do. It asks Bluetooth itself now. If there's really no answer it says that, instead of "powered off"
- Fixed: **Scan often didn't find anything.** It looked at the results after 3 seconds, while the card was still going round the channels. Now it waits until the card is done
- Fixed: **the list still showed your old network after you switched to another one.** It scans again by itself, also if you come back to the page later, and the ● is always on the access point you're on right now
- Fixed: **with no Wi-Fi connected, Scan used the parked USB adapter,** which never hears anything. It takes a card that's awake
- Fixed: **if a scan or a switch went wrong, you had to scroll all the way down to find out.** A scan says how it went right above the list, and everything else is on the line at the bottom of the window
- Fixed: "Only my network" hid your own network if its name has an accent, an emoji or a curly ’ in it
- Fixed: the Bluetooth choice on the Wi-Fi page didn't follow when you changed it on the Bluetooth page
- The Wi-Fi page asks around in the background, so it can't make Tech Station stutter, and it stops when you're not looking at it
- The signal bar has the color of your signal: green is good. Round buttons are round, ticks are white, and the cards on the Wi-Fi page lost their second border

## 3.46.0
- **Love a song, give it stars.** A heart and five stars next to what's playing, on Home and on Media. The same star once more takes them off. It's Tech Station's own list, on this PC only: your music files and your player's own ratings stay as they are
- **Shuffle and loop** next to the stars, for players that have them. Loop goes from off to all of it to this song
- **Shuffle your way.** The sliders button, or **Shuffle…** on the album shelf: all your music, only songs you love, songs with at least so many stars, or whole albums. Pick how many, let favorites come up more often, leave out the one-star songs, and never get the same artist twice in a row
- **Your movies and shows are on the Media tab too**, with bigger posters and more of them: Keep watching, two rows of shows, two rows of movies, and everything behind “All”. The controller works there like it does on Home
- **After an episode you're back where you were**: the show is open, in the same season, on the episode you just watched. Also if you started it from Keep watching. A show you open again remembers its season too, until you close Tech Station

## 3.45.1
- Fixed: **with two Bluetooth adapters, your DualShock 4 could be listed twice, and one of the two Connect buttons broke it.** A half paired leftover on one adapter looked like a normal device if the controller was paired properly on the other. Connecting it called the controller with the wrong adapter, which then turned its buttons away. The Bluetooth page says it's a leftover now, with **Forget** instead of Connect, and Home doesn't offer it any more. Your good pairing stays as it is

## 3.45.0
- **It feels like a console now.** With a controller, the ring **glides** from button to button instead of jumping, and the page scrolls along with it. It gives a little when you press, and bounces when there's nothing that way
- **The mouse pointer gets out of the way** while you use the controller, and nothing lights up under it any more. Nudge the mouse and it's back
- Rather not? **Settings → Game controller → The ring glides.** It also stays still if animations are off in Mint

## 3.44.0
- **Full screen, for real.** Press **F11**, the new button in the title bar, or **OPTIONS** on your controller. Everything grows with your screen: text, buttons, covers and posters, so you can read it from the couch. **Esc** or F11 brings the window back the way it was
- Before, your desktop's own full screen took away the Home, Media and Lab tabs, the search box and Settings, and left everything small in the middle. Now they stay at the top, with a clock next to them
- Ordinary pages stay in a column in the middle of a full screen, so a switch isn't a meter away from its name
- What Tech Station says at the bottom goes away by itself on a full screen
- **Settings → Look:** **Open full screen**, and **Bigger on a full screen** if you'd rather keep the usual size and fit more
- **Dim the lights** is **Shift+F11** now, because F11 is the full screen everywhere
- Two or three connected devices fill their row, and the covers on Media line up with their titles

## 3.43.0
- **"Your DualShock 4 is only half paired", with a button that fixes it.** Does your controller connect, but do its buttons do nothing? Plugging one into the PC can leave it half paired, and then Linux ignores it without the cable. Home and the Bluetooth page say so now. **Fix it** shows you which buttons to hold, pairs it from the beginning, and checks that its buttons really come through
- With two Bluetooth adapters, it picks the one your headphones aren't on

## 3.42.7
- Fixed: **your DualShock 4 could stop listening after DS4 Hub played a sound through it,** for example the one for unplugging. Sound messages don't ask it to keep sending buttons, and nothing did afterwards. Now DS4 Hub asks again after every sound
- Fixed: **DS4 Hub made the controller talk four times as much as needed.** Every light change or sound told it to report 1000 times a second instead of the usual 250. That's busy air for everything else on the same Bluetooth adapter, like headphones

## 3.42.6
- Fixed: **when your DualShock 4 dropped out for a moment, it started moving the mouse in Tech Station.** DS4 Hub's mouse mode jumped in before Tech Station had picked the controller up again, so for up to a second ✕ was Enter and the stick was the mouse. Now it waits
- Fixed: **the ring could keep running in one direction by itself.** If the PC was busy just when you let go, Tech Station never heard about it

## 3.42.5
- **Movies and shows you start from Home fill the screen.** Kodi remembers when you last had it in a small window, and then your movie played in that small window too. Now it goes full screen by itself, also if Kodi was open already. Rather not? Settings → **Movies fill the screen**

## 3.42.4
- Fixed: **"Something else is using the headphones' settings" and "No answer", when nothing else was.** Right after your headphones connect, the PC's Bluetooth service is busy with the sound, and Tech Station gave up at the first "busy". It connects to them by itself now, and keeps trying for a few seconds
- Headphones like the ACCENTUM Plus have two ways in to their settings. If one is taken or stays silent, Tech Station tries the other
- With two Bluetooth adapters, it uses the one your headphones are on

## 3.42.3
- Fixed: **"The headphones are connected, but keep their settings to themselves", even with your phone nowhere near.** It was Tech Station itself: after Home had a look at your noise control, it never really hung up, so the headphones told the Headphones tab someone else had their settings. Now it hangs up for real. The message is clearer about what to do too

## 3.42.2
- Fixed: **Home offered to connect your headphones over Bluetooth while they were already plugged in with USB.** The button is gone while the cable does the job. If you want Bluetooth as well, for noise control, it's under ⋮ on their card
- Fixed: **Sound settings** was missing from the ⋮ menu of headphones on a cable

## 3.42.1
- Fixed: **the shortcut that turns your DualShock 4 off could take 10 seconds or more.** It waited for any sound to finish first, and a stuck one never does. Now it cuts the sound off and turns off right away. If the shortcut itself plays a goodbye sound, that still gets to finish. If the controller stays on anyway, it tries once more
- Fixed: a sound that gets stuck in DS4 Hub, for example because the headphones went away, no longer blocks the ones after it

## 3.42.0
- **Home says when your DualShock 4 is charging, and from what:** a USB charger or power bank, or this PC. It shows up within seconds now, and it says so when it's full. Other controllers, keyboards and mice say it too if Linux knows. (The controller has to be on: one that's off doesn't tell anyone)
- **Things to do while it charges:** press ⋮ on its card for **Say it out loud**, **Breathe green**, **Tell me when it's full** and **Buzz when it's full**. The same switches are on the Controller page, under Events
- **New events in DS4 Hub:** **Put on a USB charger** and **Taken off the USB charger**, for anything you like: a sound, the light, a popup, an app or a command

## 3.41.0
- **Your movies and shows are on Home.** Got a library in Kodi? Keep going down, past the categories: **Keep watching**, your **TV shows** and your **Movies**, with their posters. Press one and Kodi plays it from where you left off. When it's over, or you stop it, Kodi closes and you're back here
- **Made for a controller:** ✕ plays, □ starts over, ○ closes what you opened. A show opens on its next episode, so ✕ ✕ and you're watching. L1 and R1 go through the seasons, and through the letters when you've opened all of them. With a mouse: right-click for **Start over**
- **Keep watching knows what's next,** also when you stopped in the credits. One poster per show
- The room takes the colors of the poster you're on
- Bonus clips that Kodi took for movies are under **Extras**, and a movie you have twice shows once. Nothing is changed in your library: Tech Station only reads it, and nothing goes online
- Drive not plugged in? Its posters go dim, and it says so
- Settings: **Movies and shows**, and **Come back after a movie**

## 3.40.0
- **Home is calmer and says more.** Your pins are slim chips now, with what's worth knowing beside the name. The five categories got bigger and each says how things are: temperatures and memory, your Wi-Fi's signal, whether the VPN is on, how many devices are connected, and your open repair jobs
- **Fixed: with a controller, you seemed to get stuck above the categories.** The ring did move on, but you couldn't see it there, and not on USB drives either
- **Album covers show up more often.** If your player doesn't hand over the cover, Tech Station looks inside the song itself, and then in its folder. Still nothing? Then there's a small square instead of a big empty one
- **Screen moods** sit under your devices if you've switched off the volume and brightness sliders, instead of on a long and nearly empty card
- The last device fills its row, **Add** and **Edit home** are small buttons at the top right, the numbers next to sliders keep clear of the knob, and names under the line of the day stay in one piece
- A pinned Security scan says when you last ran one

## 3.39.0
- **Home greets you differently now.** Over 30 hellos for the morning, the afternoon, the evening and the hours after midnight ("Still up, Sam"), plus a few for certain days. You get a new one when you open Tech Station or come back to Home after a while, never the same one twice in a row. They come with the app, so nothing goes online. Like it plain? Settings → **Different hellos**
- **The lamp turns down after midnight** on Home, Media and Lab

## 3.38.0
- **Headphones on a USB cable count too now**, and so do dongles, DACs and microphones. Plug one in and it shows up on Home, in the Lab and on the Audio page, with what it can do (say, up to 24-bit, 96 kHz) and what's playing on it right now
- For each one: send the sound there, use it for sound, the microphone or both, and **Send sound here when I plug it in**
- **Match the music's sample rate:** CDs and most FLACs are 44.1 kHz, but Linux turns everything into 48. Switch this on and songs play the way they were made, if your gear can do it. Off until you turn it on
- **The Headphones tab is a home for Sennheisers, cable or not.** It knows when the ones on the cable are the ones you paired, keeps their noise control and equalizer next to it, and can let go of Bluetooth without the music stopping. New card: what works over Bluetooth, USB-C and the audio cable
- USB outputs go by their model now, not "Sonova Consumer Hearing ACCENTUM Plus Analog Stereo"

## 3.37.0
- **Your gear has a place of its own.** The Lab shows everything you own, plugged in or not, each with a button to its page. Click what you have under **What else do you have?** Things you plug in or pair are added by themselves, and **Something else…** is for anything that isn't in the list, with room for notes
- **New page: Flipper Zero.** Its battery, firmware and microSD card at a glance, the first steps with a new one, and what it's good for in plain words. If Linux won't let you talk to it, one button fixes that (qFlipper needs it too)

## 3.36.1
- Fixed **Update now** going round in circles: if you once installed a test version, it kept installing that same one and kept saying there's an update. Updating always gets the newest release now, and still never touches changes of your own

## 3.36.0
- **Two new tabs next to Home: Media and Lab**
- **Media** is the comfy one: what's playing with a big cover, six albums from your own shelf, and the players, drives and films you have to watch with. **Dim the lights** (F11) fills the whole screen with the cover, the song and a clock. Any key brings the lights back, and space and the arrows still work the music
- **Lab** is the nerdy one. **On the bench** shows what you plug in by itself: a Flipper Zero, a USB Wi-Fi adapter, a VR headset, a phone, a controller, an ESP32, Arduino or Pico, a radio stick or a capture card, each with one button for what you'd do next. Below that: what your last drive found, your scanning and tinkering pages together, and what this PC is made of, with a **Copy** button for when you ask for help
- Ctrl+1, Ctrl+2 and Ctrl+3 switch tabs. With a controller: L2 and R2. Settings can hide Media and Lab

## 3.35.0
- **Albums when it's quiet.** When nothing plays, a few albums from your own music folder wait on Home. Click one and it plays, start to finish, in the player you like. **Others** deals new ones. While music plays, **Albums** on the music card turns the card over. Works with covers next to the songs and covers inside FLAC, MP3 and M4A files. Nothing goes online and nothing is written down about what you play
- **Drives can open at login.** Got a drive inside your PC that you have to click every time? Drives → **Open at login**. No password, and it can't keep your PC from starting. Drives inside the PC have a **Mount** button now too

## 3.34.0
- **The album cover lights the room.** While music plays, Home glows in the cover's two strongest colors and fades over to the next one. Black and white covers get the usual warm lamp. Don't want it? Settings → **The cover lights the room**

## 3.33.0
- **Home is a hub for your whole PC now.** Keep your own **folders and apps** at the top, next to your pinned pages: press **＋ Add**. Right-click one to move it or take it off. You put them there yourself, and nothing is written down about what you open
- **USB drives and sticks** show up there by themselves, with the space that's left and an **Eject** button
- **Volume and brightness** in one slim card, with night light. The Now playing card has the volume too, and a button to send the sound somewhere else
- **Screen moods:** Movie, Night, Gaming and Quiet, plus your own presets from the Display page. Press one again and everything goes back to how it was. Movie also keeps the screen awake
- **Still running:** a backup, a recording or a drive job gets a quiet line on Home while it runs
- **Phone Keys** has a spot on Home that says if your phone is connected
- **The line of the day can be sharp instead of kind:** Sun Tzu, Machiavelli, Gracián and La Rochefoucauld on standing your ground and seeing through people. The small button next to the line swaps them, and so does the switch in Settings
- When memory runs out, Home says **which app has the most of it**
- **Warmer:** a second glow low on the page, and the light follows the time of day. On a big window the album cover and the categories grow
- **The search box finds your apps too**, and Enter opens them
- New here? Home says hello first, and leaves the talk about backups for a few days later. "What do you need?" is one line once you've pinned something yourself
- Alt+1 to Alt+5 open the categories
- **Album covers from the web are off until you turn them on** (Spotify and other streamers; covers on your PC always work). The Now playing card has a button for it
- Every new piece has its own switch in Settings → Home & page list
- Fixed: **a pink line stayed around whatever you clicked.** It's there to find your way with the keyboard, and now goes away when you use the mouse
- Fixed: **"br-connection-not-supported" when changing noise control.** Headphones hide their settings while another app has them. Tech Station now asks again, tries where they were last time, explains it in plain words, and always offers "Try again". Just opening Home doesn't complain any more
- Fixed: **volume sliders on the Audio page did nothing with the arrow keys or a controller**
- Fixed: with music playing, **the window couldn't be made narrower** than about 1140 pixels
- Fixed: a category you left open came back open below the edge of a small window, and looked broken. Home starts with all of them closed now
- Fixed: a notice with a number in it was made again every time the number changed, so its button could vanish under you
- Fixed: one or two pinned pages took up half the window each, a double gap above the music, and a dashed line at the bottom edge
- Fixed: ejecting a drive froze the window until it was done

## 3.32.0
- **Control Tech Station with a game controller.** Press any button while its window is in front and a ring shows where you are. D-pad or left stick to move, ✕ to open, ○ to go back, L1 / R1 for tabs, right stick to scroll. On Home, □ pins a page and △ plays or pauses your music. The bar at the bottom says what the buttons do, with the letters that are on your controller
- Sliders and numbers: ✕ to take hold, left and right to change, ✕ when you're done. Lists open in a bigger one that's easy to walk through
- **Text boxes: type on your phone.** ✕ on one (or a question that wants you to type something) shows a note under it that points you to Phone Keys: open the app and connect, or which phone is already connected. ✕ again when you're done. No Phone Keys yet? It says where to get it
- **It's careful.** It only listens while Tech Station is in front, so it never clicks anything while you play. Any question starts on Cancel, so a stray ✕ can't erase something
- DS4 Hub's mouse mode waits while Tech Station is in front, so nothing happens twice. AntiMicroX open? Then Tech Station leaves the controller to it
- Don't want it? Settings → **Game controller**

## 3.31.0
- **A comfier look.** The whole app is a warm near-black now instead of a cold one, with rounder cards and buttons and no thin outlines. Your accent color, text size and everything you arranged stay as they were
- **Home says hello**, with your name if you gave Linux one. Change it or empty it in Settings → **Your name**. It stays on this PC
- **Now playing got a big cover**, and the card glows in its colors. It sits beside your connected devices when there's room, and above them when there isn't. Very bright covers are held back so the text stays easy to read
- Buttons that belong together, like the noise control modes and the tabs on a page, look like one piece

## 3.30.0
- **Now playing, at the top of Home.** The album cover, the song, who it's by, the album, who the album is by (when that's someone else) and the year, with how far in you are and buttons for back, pause and next. Click the cover to open the player
- Works with anything that shows up in your desktop's own sound menu: Spotify, Strawberry, Rhythmbox, VLC, music and videos in your browser. Several open? You see the one you started last. Nothing open? Nothing there
- Covers normally come from a file on your PC. Spotify and other streamers only give a web address, so that picture is fetched from them, while Home is open. The new switch on the **Privacy** page stops that, and "Only while my VPN is on" and "Never" count for it too. Nothing about what you play is saved
- Don't want it? Settings → **Now playing**

## 3.29.2
- Fixed: **quitting or updating while a USB stick was being written left it half-written.** The part that writes now finishes by itself if Tech Station closes, updates or crashes. The same goes for Ventoy, formatting, wiping, the quick fake test, system snapshots and installing tools. If you open Tech Station again meanwhile, it won't start a second job on the same stick
- **Quit asks first when something is running**: USB jobs, backups, recordings, instant replay, wardriving, moving someone's files and saving network traffic. It says what happens to each. So do closing the window with the tray icon off, updating, running the installer, and loading or resetting your settings. "Restart into…" mentions them too
- Fixed: **a display preset picked from the tray could leave you with a black screen.** Now you get the same 15 seconds to keep it as on the Display page, and it's only remembered if you do. No question if your screens don't change
- Fixed: **things you clicked in the tray menu could fail without a word**, because the message went to the window you had closed. Wi-Fi switching, Restart into…, wardriving, power modes and display presets now answer with a notification. Don't want them? Settings → Notifications
- Fixed: **turning instant replay off left the last clips on your drive** until the next time you used it. They're deleted right away now, and any old ones when Tech Station starts. Replays you saved stay
- "Restart into… BIOS" no longer offers "restart later", which never worked
- A stopped backup no longer says it will carry on where it left off when it can't

## 3.29.1
- Fixed: the "how full is it" bars on Drives swelled into big red blocks on rows with buttons. They're thin everywhere now
- Fixed: the volume sliders on Audio had square knobs. They're round, like the other sliders

## 3.29.0
- **A new Home.** The big list of every page is gone. In its place are five doors (System, Wireless, Security, Devices, Repair kit): click one and its pages open right below, with an icon and a plain line about each. It remembers which one you left open. Your own categories, order, names, pins and hidden pages all carry over
- **What's connected, at the top of Home.** Your Bluetooth devices with their battery, Disconnect under ⋮, one-click Connect for the ones you've paired before, and "+ Add a device", which goes straight to searching
- **Noise control on Home**, for headphones that have a driver (Sennheiser ACCENTUM and relatives so far): Noise cancelling, Adaptive, Transparency or Off, plus the strength slider that goes with it. The ⋮ button has the equalizer and the rest. Home asks the headphones for as little as it can and lets go after 20 seconds, so your music keeps the radio and the app on your phone can get in
- **Home says so if something is searching for Bluetooth devices while your headphones play**, since that can make the sound stutter. Scan Lab and Wardriving keep searching until you press Stop
- On a big screen, Home stays together in the middle instead of stretching from edge to edge
- "What do you need?" stays when you pin something. Before, your first pin made it vanish. Don't want it? Press Hide
- "I fix PCs for people" is now "Pin these to the top", behind the Repair kit door
- Home tells you if you've **never** made a backup. "Don't remind me" makes it stop for good
- Keyboard and screen readers: you can see where you are now (a ring in your accent color), the Menu key or Shift+F10 pins a page, pinning something no longer loses your place, and screen readers read out what each page is for
- Settings has switches for the connected devices and for "What do you need?"
- Fixed: going quickly from one place that uses the headphones' settings to another could cut off the second one

## 3.28.2
- Fixed: **half of the last page stayed on screen** after switching pages or scrolling, on PCs with an NVIDIA card. It's a bug in some NVIDIA drivers (580.119.02 and up, fixed in 595.45.04). Tech Station now draws the window once more when it stops moving, which clears it
- Fixed: **"Open your VPN app" could do nothing.** It only knew a few apps by name, and said it worked even when it didn't. Now it opens whichever VPN app is in your menu, however you installed it, and tells you if it won't start. No VPN app? It opens Linux's network settings
- Network safety: one "Open your VPN app" button instead of up to four

## 3.28.1
- Fixed: **Network safety could say "Something is pretending to be the router" when nothing was**, for example with a VPN on. It took any address that shares the router's hardware address as an attack. Now it first checks that the address belongs to this Wi-Fi, and whether the router is still the one it remembers
- Real spoofing still gets the red warning: something on this Wi-Fi shares the router's address, and that address changed or Tech Station hasn't seen this network before

## 3.28.0
- Fixed: **display settings didn't survive a logout or restart.** Resolution, refresh rate, rotation, layout, software dimming and color tuning are now saved the moment you set them, and come back when Tech Station starts at login
- It remembers one layout per set of plugged-in screens, so a "TV only" setup doesn't come back when the TV isn't there. If you change your screens in Cinnamon's own Display settings later, that wins
- Don't want it? Switch off **Remember my screens** on the Display page
- Fixed: dimming a screen wiped its color tuning, and color tuning undid the dimming

## 3.27.0
- **Tells you when your Linux drive is filling up, and what's filling it.** "Your Linux drive is getting full: 7.9 GB left. Biggest: System snapshots (Timeshift): 42.0 GB". On Home and as a notification, before it runs out and apps start failing in strange ways
- Drives: a new **Space** card. "What's using it?" sorts it out by name (Timeshift, Steam, AI models, Flatpak apps, the Trash, your folders) with what you can do about each. It only looks and never deletes anything
- It asks for no password. If there are folders only the administrator can see, it says so and how big they are
- Settings → Notifications has a switch for it

## 3.26.0
- **Search for your town on the map**, in Scan Lab and Wardriving. Type a town or ZIP above the map and press Enter, and it goes there. Handy for "Set my spot" when the map starts out in the wrong place
- What you type goes to OpenStreetMap once, when you press Enter and not while you type. It follows "Only while my VPN is on" and "Never", and shows up in "What went out"

## 3.25.1
- Fixed: **"Set my spot" looked like it did nothing** in Scan Lab. It was waiting for you to click the map, but only said so in small print below it, often off-screen. Now it scrolls to the map, zooms in on where it thinks you are, and says "Click where you are" across the top. It tells you when it's saved, too
- Fixed: a click with a slightly shaky mouse counted as dragging the map, so your spot wasn't saved
- Hidden Wi-Fi is matched to its router in more cases, like when the router changes the start of the address too

## 3.25.0
- Scan Lab: the **Full list names things too**. It said "(no name)" for everything the By type view already had a name for. Wardriving's live list does the same now
- **Click a row in the Full list** to read what it's sending, like in By type
- **Name it yourself**: a "Name it" button on anything whose address stays put (or double-click it in the Full list). Only you see it, it's kept on this PC, and "Forget where I've been" clears it. Phones and most trackers change address every few minutes, so a name can't stick to those
- A device that gives no name but does say what it is gets called that: "Samsung TV or streamer" instead of "Samsung device"
- Hidden Wi-Fi in the Full list says which named network it seems to share a router with
- The Maker column shows who made it even when the address is made up, if the device says so

## 3.24.0
- Privacy opens on a new **Dashboard**: a score out of 100 for how private this PC is, what's worth fixing first, and how much each fix adds. What it can't check says so and stays out of the score
- **Change Linux's own settings right there**: firewall, a made-up address on every Wi-Fi, keeping your PC's name from the network, "is the internet up?" checks, screen lock, screen-off time, lock on sleep, recent files, and closing your home folder to other accounts. Switch off to put it back
- It also looks at: programs going around your VPN, leaks, open ports, usage reporters, microphone and camera, Flatpaks that can open all your files, drive encryption, and automatic login. It only looks, and nothing leaves the PC
- What was on the Privacy page is now its **Going online** tab
- Settings → **Password prompts**: "Don't ask for everyday settings". Tech Station still never runs as administrator, and still asks before erasing drives, reading network traffic or keys, installing things, starting Windows, or turning protection off
- Audio: use **any equalizer app**, not just JamesDSP. Pick it under "Equalizer & effects". **Automatic** uses whichever one is open, or else the one you have installed
- **Easy Effects** works like JamesDSP does: switch presets and turn effects on or off from here (it has no way to save a preset from outside, so that's done in Easy Effects)
- Any other app in your menu can be picked too, and opened from here
- Changing the output no longer pulls apps out of Easy Effects, and it says so if two effects apps are on at once
- Backups: new backups include Easy Effects presets too
- Fixed: the page froze for a moment when opening JamesDSP, and kept saying "Not running" after it had started
- Fixed: **"Only while my VPN is on" trusted a VPN that leaks name lookups.** If the names of the sites you open are looked up outside the VPN, it no longer counts as on. Network safety shows it too, and says which server is hearing them
- Fixed: **"Forget where I've been" left things behind**: routers by Wi-Fi name, networks you said are yours, names you gave devices, and signal walks. It takes those too now, and wipes old lookups so they can't be read back out of the file. Network safety will treat your router as new once
- It also tells you that backups you made earlier still have those things
- Fixed: making a backup left a copy of your wardriving database that other accounts on the same PC could read
- Fixed: Network watch looked up device names even with Tech Station set to never go online

## 3.23.0
- Scan Lab: **nameless Bluetooth devices get names** like "Apple device", "Android phone or tablet" or "Samsung device", going by what they broadcast
- **Click anything** in Around you to read everything it's sending in plain words: who made it, what it can do, whether its address is real or made up, and the raw bytes. All from lists on your PC, nothing is looked up online
- More makers are recognised: Tech Station now also uses the maker lists that come with Linux
- Fixed: some Bluetooth devices with a made-up address were shown with the wrong maker
- Scan Lab settings: **Keep this card for listening**. Your internet stays on your other card, and nothing connects with this one, even after a replug or a restart. For USB adapters that get stuck on the last network they joined, like the ALFA AXM
- Scan Lab notices when the card is stuck on one channel while your other card hears more, and walks you through fixing it
- Fixed: Wi-Fi Hub put your internet straight back on the USB adapter whenever you plugged it in, even if you only use it for scanning
- Fixed: a scan didn't pick up again if the card was unplugged and came back switched off

## 3.22.0
- Home: **a kind word a day**. One line at the top, a new one each day. They're built in, so nothing goes online. Settings → Home & page list turns it off
- Home: **your weather**. Temperature, the next day's low and high, and when rain or snow starts or stops. **Off until you turn it on**, because it has to go online. Pick a town, or let this PC go by the places it already knows
- The weather service gets a spot within about 5 miles of you, never the exact one. It has its own switch on the Privacy page, follows "Only while my VPN is on" and "Never", and shows up in "What went out"
- "Forget where I've been" forgets your weather town too

## 3.21.0
- **A Home page instead of the long sidebar.** Every page on one screen, each with a plain line about what it's for. The Home button is top left (or Alt+Home)
- Inside a page there's a short list of just that category, with the others folded. The list button in the title bar hides it for good
- **Pin** the pages you use most: the button in the title bar, or right-click a page on Home. Until you pin something, Home offers the common jobs ("My Wi-Fi is slow", "Back up my files")
- Home tells you when something needs a look: problems in the log, a processor that stays hot, memory running out, a backup that's over two weeks old. When all is well it says nothing
- Search moved to the title bar, so it's on every page, and results get the whole window
- **Customize sidebar** is now **Edit home**. Your order, names and hidden pages came along
- A fresh start opens on Home. For a different page, or the one you were on last: Settings → Open on. The tray icon still brings back the page you were on

## 3.20.0
- **Search understands plain English.** "My computer is slow", "no sound" or "is someone on my network" now find the right page. Before, every word had to be on the page, so most real questions found nothing
- Searching "wifi" also finds everything spelled "Wi-Fi"
- Looking for printers or a virus scan? Search now says where that lives instead of finding nothing
- Fixed: opening Settings forgot your "Open on" page if its add-on wasn't installed at the time

## 3.19.0
- New **Privacy** page (under Security). See everything Tech Station may send, switch it off piece by piece, and see what went out since you opened it. One setting makes the whole app go online **only while your VPN is on**, or **never**
- **It knows where you are without asking anyone.** Mark your spot once and it learns the Wi-Fi around it. From then on it recognises the place by itself, with nothing sent. Works for as many places as you like, and it notices when you're somewhere new instead of pretending you're at your saved spot
- Looking up places online is now **off by default**. If you want it for somewhere new, there's a "Look it up once" button, and the answer is remembered so nobody gets asked twice
- Scan Lab: the plane sites no longer get your position to within about 1 km. They get a box about 15 miles wide that you're somewhere inside
- **Forget where I've been**: one button for places, saved spot, remembered lookups, headphone locations and map pictures
- Fixed: your settings (with your saved spot and WiGLE token) and wardriving database could be read by other accounts on the same PC. Now only you can
- Network safety and Security scan respect the new setting too

## 3.18.0
- Scan Lab: **Around you** now sorts everything by type, with a live count for each: phones, headphones, watches, cars, TVs, smart home, open Wi-Fi, hidden Wi-Fi and more, with anything on the watch list first. Click a type to open it
- Copies are folded together, so a hotel's nine access points are one row, and a hidden network says which box it looks like it comes from
- Closest things rise to the top as you move, without jumping around on every scan. Things that just showed up are marked "new"
- Show only Wi-Fi or only Bluetooth, sort by closest, newest or name, or switch back to the full list with every address

## 3.17.4
- Fixed: Scan Lab couldn't show planes (error 400) if you'd marked your spot on a repeat of the world map. That saved a position that doesn't exist. A spot saved that way is put right by itself
- Maps: dots and your position no longer go missing after dragging sideways past the edge of the world
- Fixed: the dropdown arrows in Scan Lab's settings pointed sideways

## 3.17.3
- Scan Lab: a new first tab, **Around you**, lists every Wi-Fi network and Bluetooth device it hears, with anything flagged at the top. Before, you only saw flagged things, so a working scan looked empty
- Scan Lab: the settings fold away, so results aren't at the bottom of the page
- Fixed: Scan Lab said "Looking…" forever when the plane sites weren't answering. Now it says so and when it'll try again. Point at it for the exact reason

## 3.17.2
- Fixed: Encryption couldn't make new keys when Tech Station was opened from the menu ("cannot open /dev/tty")
- Fixed: new RSA 4096 keys could sign but nobody could encrypt a message to them. RSA keys made before this need replacing if you want to receive encrypted messages
- Fixed: encrypting with "sign it too" always failed
- Clearer messages when a key is made, cancelled, or can't be made

## 3.17.1
- Fixed: Wardriving and Scan Lab could hear only the router you're connected to, when an earlier Wi-Fi scan had hung and was blocking the card. Now that scan is called off so a real one can run
- Scan Lab: warns when all the Wi-Fi it hears is on one channel, since that usually means the card isn't really scanning
- Scan Lab: says so when planes can't show because it doesn't know where you are, and **Set my spot** lets you click it on the map
- Fixed: Bluetooth scanning stopped for good if an adapter was unplugged, or Bluetooth restarted, during a scan. Now it picks up again by itself
- Your Bluetooth adapter choice is remembered by its address, so it stays right when Linux numbers them differently
- Fixed: an old Bluetooth error stayed up after switching to an adapter that works
- Fixed: packet captures ran long, and could say 0 bytes, on a quiet network
- Fixed: a network with odd characters in its name broke the Google Earth export

## 3.17.0
- Audio → **Headphones**, a new tab: noise cancelling, adaptive, transparency and wind reduction, a 5-band **equalizer** with presets (and your own), bass boost, touch, wearing and call settings, battery and firmware version. All of it is changed in the headphones themselves, no phone app needed. The first driver is for **Sennheiser ACCENTUM / MOMENTUM**, made around the ACCENTUM Plus
- **Multipoint**: see every device your headphones remember and which ones are connected, then connect, disconnect or swap them
- **Find them**: follow the signal, play a loud sound, and (if you switch it on) see where you last used them
- Other headphones can get a driver too: one Python file, no window code. See `docs/headphone-drivers.md`

## 3.16.2
- Fixed: Wardriving and Scan Lab could hear no Wi-Fi at all, with "Device or resource busy (-16)", when Linux was already scanning with that card. Now it tries again quickly, and if the card is still busy it uses what the other scan heard
- Scan Lab: waits for both radios before saying there's nothing to flag

## 3.16.1
- Scan Lab: shows **what it's hearing** while it scans ("Hearing 14 Wi-Fi networks and 23 Bluetooth devices"), with a button to see the full list
- Scan Lab: tells you when weak guesses are hidden, instead of only saying nothing's there
- Fixed: Scan Lab said "Nothing suspicious in range" even when a radio wasn't hearing anything at all. Now it says so, and what to try

## 3.16.0
- **A shorter sidebar**: 29 pages in 5 categories, down from 37 in 7. Nothing was removed; pages that belong together are now tabs of one page:
  - **Display & graphics**, **Power & restart** (Restart into… lives here), **Jobs** (with Customers), **Android dev** (all four pages, now under Devices), and the channel planner is a tab in **Wi-Fi**
  - **Settings** is the gear button at the top right
- Clearer names: Toolbox is now **Security tools**, Crypto is **Encryption**, Pentest is **Security scan**, Safety check is **Network safety**, Capture is **Capture card**. Search still finds the old names
- Phone Keys moved next to Phone
- Fixed: long pages had a black strip around the cards
- If you arranged the sidebar yourself, your order and category names are kept. Shortcuts like `tech-station --page graphics` still work

## 3.15.0
- Health → **Checkup**: a 3-minute diagnostic. Works the processor, memory and drive hard, checks every answer, and says in plain English whether the PC is stable, cool and up to speed. Results are kept, so you can compare
- Repair kit: a checkup can go on a job report as before and after ("11°C cooler under load"), and it's on the toolkit stick too: `bash station-diag.sh --checkup`
- Health → **Over time**: is cooling getting worse at the same work, are the fans working harder, and how fast are the drives wearing out, with a forecast. The drive part is a tiny once-a-day background job that only reads, and it's off until you switch it on
- Health: **click any moment on a graph** to see which apps were busy and holding memory. Things that went wrong are marked on it
- Health: warns you **before** memory runs out, with the biggest apps by name, and points out apps that keep growing
- Health: says when the processor or graphics card is **being held back**, and whether that's heat, power, or your own setting

## 3.14.1
- Settings → Updates: says that a brand-new version can take about 5 minutes to show up, instead of insisting you have the newest

## 3.14.0
- Health: **What went wrong** — the last 7 days from your PC's own logs, in plain English: apps closed because memory ran out, drive errors, overheating, graphics hiccups, crashes, services that didn't start, and times it went off without shutting down. Each says what to do about it, and you can clear them
- Health: **temperature graph** of the last hour with the highest point, plus CPU and memory graphs under the new **Details** tab. Kept in memory only, while Tech Station runs
- Health no longer wakes a sleeping NVIDIA card to ask how warm it is

## 3.13.2
- Audio: the **Codecs** area is now a tidy table, has its title back, and leaves out HDMI/DisplayPort outputs you aren't using
- Audio: sliders, icons and mute buttons line up, and long names end in "…" (hover to see all of it)
- Fixed: Bluetooth headphones on their best codec (LDAC, aptX HD…) were shown as SBC
- Fixed: codecs your headphones can't use were listed as supported

## 3.13.1
- Audio: a **Codecs** area — the sound chip, the format each output is running at, and which Bluetooth codec (SBC, AAC, aptX, LDAC…) your headphones are using, plus the others they support

## 3.13.0
- New **Wallet** tab (Security): make or import a cryptocurrency recovery phrase and see its addresses and watch-only key, for Bitcoin, Ethereum, Litecoin and Dogecoin. Built on the vetted bip_utils library, never goes online, and only makes and reads keys — it never sends or spends. Saved wallets are encrypted on disk with GnuPG; your passphrase stays between you and gpg

## 3.12.1
- Sidebar: a new **Security** category (Network watch, Packet sniffer, Pentest, Safety check, Crypto, Toolbox), split out of the crowded Wireless list. Your own arrangement is kept; only pages still in their default spot move
- Distinct icons for the Crypto and Safety tabs

## 3.12.0
- New **Crypto (PGP)** tab: encrypt, decrypt, sign and verify text, and manage your keys (make, import, export, delete) — a friendly face on GnuPG. Your passphrase stays between you and gpg
- New **Toolbox** tab: see which security tools are installed (Nmap, Wireshark, tcpdump, Aircrack-ng, John the Ripper, Hashcat, GnuPG), launch them, check for updates and install or reinstall them

## 3.11.0
- New **Pentest** tab (Wireless): scan your own network for open ports and risky/plaintext services, check any site or device's TLS certificate and encryption, and read your Wi-Fi's security. Look-only — it connects and reads, never logs in or attacks. Locked behind one box: you confirm you own the systems or are allowed to test them
- Packet sniffer: **open a saved .pcap** in the Packets tab

## 3.10.0
- Packet sniffer: a Packets tab that reads the packets themselves on your own network, explained in plain English, with search, whole conversations and raw bytes. Off until you switch on "This is my own network"

## 3.9.0
- Settings → Updates: check GitHub for a new version, by hand or once a day, see what changed, and update with one button

## 3.8.0
- Bluetooth: connect and disconnect your devices, with live status and battery
- Bluetooth: find and pair new devices, rename or forget them, and see why something won't connect

## 3.7.0
- Packet sniffer: sort devices and sites by privacy risk, type, signal, traffic or name
- Fixed: Stop didn't end the sniffer or Network watch
- Fixed: Network watch now always puts devices back the way they were

## 3.6.0
- Scan Lab: monitor mode for Wi-Fi adapters that support it
- Scan Lab and Wardriving: pick which Wi-Fi and Bluetooth adapter to use

## 3.5.0
- New add-on, Scan Lab: flags police, surveillance, drone and tracker signals nearby, and shows the planes overhead
