import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import shared


class CatalogTest(unittest.TestCase):
    def test_default_removal_and_restore_preserve_weights(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = root/"runtime"
            runtime.mkdir()
            (root/"configs/models").mkdir(parents=True)
            (root/"models").mkdir()
            checkpoint = root/"models/local.gguf"
            checkpoint.write_bytes(b"test checkpoint")
            config = shared.build_model_config({"name":"local","backend":"cloud-proxy","model":"local.gguf"})
            base = root/"configs/models/local.yaml"
            base.write_text(yaml.safe_dump(config))
            with patch.multiple(shared,ROOT=root,RUN=runtime):
                self.assertEqual(set(shared.models()),{"local"})
                shared.unregister_config("local")
                self.assertEqual(shared.models(),{})
                self.assertTrue(base.is_file())
                self.assertTrue(checkpoint.is_file())
                shared.register_config(config)
                self.assertEqual(set(shared.models()),{"local"})
                shared.unregister_config("local")
                self.assertEqual(shared.models(),{})
                self.assertTrue(checkpoint.is_file())

    def test_registration_rejects_arbitrary_backend(self):
        with self.assertRaises(ValueError):
            shared.build_model_config({"name":"x","backend":"shell","model":"local.gguf"})

    def test_llama_accepts_mtp_and_vision_together(self):
        config = shared.build_model_config({"name":"vlm-mtp","backend":"llama.cpp",
            "model":"base.gguf","draft_model":"mtp.gguf","mmproj":"vision.gguf"})
        self.assertEqual(config["known_usecases"],["chat","vision"])
        self.assertEqual(config["known_input_modalities"],["text","image"])
        self.assertEqual(config["draft_model"],"mtp.gguf")
        self.assertEqual(config["mmproj"],"vision.gguf")


if __name__ == "__main__":
    unittest.main()
