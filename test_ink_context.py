"""Offline continuous-symbol tests without reading the original CROHME archive."""
import base64
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

import train_ink_context as context
from trajectory import feature


INK = [
    [[0, 0], [0, 20]],
    [[10, 11], [26, 11]],
    [[18, 3], [18, 18]],
    [[36, 2], [36, 19]],
]


class ContextTests(unittest.TestCase):
    def test_optional_when_weights_missing(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(context, "MODEL", Path(tmp)/"missing.npz"):
            self.assertIsNone(context.export_context())

    def test_equivalent_geometry(self):
        moved = [[[3*x-51, 3*y+19, 0, .8] for x, y in s] for s in INK]
        before = context.extra(context.geometry(INK), [1, 2])
        after = context.extra(context.geometry(moved), [1, 2])
        self.assertEqual(before.shape, (16,))
        np.testing.assert_allclose(before, after)
        self.assertTrue(np.isfinite(context.extra(context.geometry([[[0,0]]]), [0])).all())

    @unittest.skipUnless(context.MODEL.exists() and shutil.which("node"),
                         "requires the optional continuous symbol weights and Node")
    def test_js_matches_quantized_linear_layers(self):
        model = context.export_context()
        self.assertEqual(len(model["classes"]), 75)

        def weights(key):
            block = model[key]
            raw = np.frombuffer(base64.b64decode(block["data"]), np.int8)
            scales = np.asarray(block["scales"], dtype=np.float32)
            return raw.reshape(-1, len(scales)) * scales

        ids = [1, 2]
        x = np.r_[feature([INK[i] for i in ids]), context.extra(context.geometry(INK), ids)]
        z = np.clip((x-model["center"]) * model["inverse"], -5, 5)
        h = np.maximum(z @ weights("w1") + model["b1"], 0)
        logits = h @ weights("w2") + model["b2"]
        expected = np.exp(logits-logits.max())
        expected /= expected.sum()
        script = """
          const data = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
          globalThis.INK_DATA = {context: data.model};
          require('./web/stroke-model.js');
          require('./web/ink-context.js');
          const scores = predictContext(data.strokes, data.ids);
          process.stdout.write(JSON.stringify(scores));
        """
        payload = json.dumps(dict(model=model, strokes=INK, ids=ids))
        run = subprocess.run(["node", "-e", script], cwd=context.ROOT, check=True,
                             input=payload, text=True, capture_output=True)
        result = json.loads(run.stdout)
        self.assertEqual(len(result), 5)
        for i, (name, score) in zip(np.argsort(-expected), result):
            self.assertEqual(name, model["classes"][i])
            self.assertAlmostEqual(score, expected[i], places=5)


if __name__ == "__main__":
    unittest.main()
