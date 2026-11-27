import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"backends"))
from whisper import transcript_result


class WhisperTest(unittest.TestCase):
    def test_timestamp_units_and_full_duration(self):
        data = {"result":{"language":"ko"},"transcription":[
            {"offsets":{"from":250,"to":6100},"text":" hello"}]}
        result = transcript_result(data,6.4,"auto")
        self.assertEqual(result["segments"][0]["start"],250_000_000)
        self.assertEqual(result["segments"][0]["end"],6_100_000_000)
        self.assertEqual(result["duration"],6.4)
        self.assertEqual(result["language"],"ko")
        self.assertEqual(result["text"],"hello")
        self.assertEqual(transcript_result(data,4.45,"auto")["segments"][0]["end"],4_450_000_000)
