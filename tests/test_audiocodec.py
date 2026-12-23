"""python3 -m unittest discover tests   (parsing codecs, formats and the sound chip for the Audio tab)"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import audiocodec as ac  # noqa: E402


class Codecs(unittest.TestCase):
    def test_hda_chip(self):
        text = "Codec: Realtek ALC256\nAddress: 0\n\nCodec: Intel Comet Lake HDMI\n"
        self.assertEqual(ac.parse_hda(text), ["Realtek ALC256", "Intel Comet Lake HDMI"])
        self.assertEqual(ac.parse_hda(""), [])

    def test_format(self):
        self.assertEqual(ac.pretty_format("s16le 2ch 48000Hz"), "16-bit · 48 kHz · stereo")
        self.assertEqual(ac.pretty_format("s24le 2ch 44100Hz"), "24-bit · 44.1 kHz · stereo")
        self.assertEqual(ac.pretty_format("float32le 1ch 96000Hz"), "32-bit float · 96 kHz · mono")
        self.assertEqual(ac.pretty_format(""), "")

    def test_bt_codec_from_profile(self):
        self.assertEqual(ac.codec_name("a2dp-sink-aac"), "AAC")
        self.assertEqual(ac.codec_name("a2dp-sink-ldac"), "LDAC")
        self.assertEqual(ac.codec_name("a2dp-sink-aptx_hd"), "aptX HD")
        self.assertEqual(ac.codec_name("a2dp-sink"), "SBC")          # bare = SBC
        self.assertEqual(ac.codec_name("headset-head-unit-msbc"), "mSBC (call)")
        self.assertEqual(ac.codec_name("off"), "")

    def test_bare_profile_is_the_best_codec(self):
        """PipeWire names the headphones' top codec plain 'a2dp-sink'; only the description says which it is."""
        card = {"active_profile": "a2dp-sink", "profiles": {
            "off": {"description": "Off", "available": True},
            "a2dp-sink-sbc": {"description": "High Fidelity Playback (A2DP Sink, codec SBC)", "available": True},
            "a2dp-sink-aptx_hd": {"description": "High Fidelity Playback (A2DP Sink, codec aptX HD)", "available": False},
            "a2dp-sink": {"description": "High Fidelity Playback (A2DP Sink, codec LDAC)", "available": True},
            "headset-head-unit": {"description": "Headset Head Unit (HSP/HFP, codec mSBC)", "available": True}}}
        self.assertEqual(ac.active_codec(card), "LDAC")
        self.assertEqual(ac.available_codecs(card["profiles"]), ["SBC", "LDAC"])  # aptX HD: available is false
        self.assertEqual(ac.active_codec({**card, "active_profile": "headset-head-unit"}), "mSBC (call)")
        self.assertEqual(ac.active_codec({**card, "active_profile": "off"}), "")
        self.assertEqual(ac.active_codec({}), "")

    def test_codec_id_fallback(self):
        self.assertEqual(ac.codec_name("a2dp-sink", "", "ldac"), "LDAC")   # description missing or translated
        self.assertEqual(ac.codec_name("a2dp-sink", "(A2DP Sink, codec aptX-LL)"), "aptX LL")
        self.assertEqual(ac.codec_name("a2dp-sink", "(A2DP Sink, codec Shiny New)"), "Shiny New")

    def test_available(self):
        profiles = {"a2dp-sink-sbc": {"available": "yes"}, "a2dp-sink-aac": {"available": "yes"},
                    "a2dp-sink-ldac": {"available": "no"}, "headset-head-unit": {"available": "yes"},
                    "off": {"available": "yes"}}
        self.assertEqual(ac.available_codecs(profiles), ["SBC", "AAC"])  # LDAC unavailable, non-a2dp skipped
        self.assertEqual(ac.quality_note("LDAC"), "highest quality")


if __name__ == "__main__":
    unittest.main()
