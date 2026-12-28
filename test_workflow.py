import hashlib
import json
import os
import pathlib
import subprocess
import tempfile
import unittest
import zipfile

import yaml


class PackageTests(unittest.TestCase):
    def setUp(self):
        workflow = yaml.safe_load(pathlib.Path(__file__).with_name(".github").joinpath("workflows", "publish.yaml").read_text())
        step = next(item for item in workflow["jobs"]["publish"]["steps"] if item.get("id") == "pack")
        code = step["run"].split("<<'PYTHON'\n", 1)[1].split("\nPYTHON", 1)[0]
        self.module = {"__name__": "pack"}
        exec(compile(code, "publish.yaml", "exec"), self.module)
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.original = os.getcwd()
        os.chdir(self.directory.name)
        self.addCleanup(os.chdir, self.original)
        subprocess.run(["git", "init", "-q"], check=True)
        self.requirement = pathlib.Path("project/requirements/test/APP-001-demo")
        self.requirement.mkdir(parents=True)
        pathlib.Path("project/vision.yaml").write_text("vision: {}\n")
        self.requirement.joinpath("requirement.yaml").write_text(
            "id: APP-001\nassurances:\n- name: behavior.gherkin\n  parameters:\n"
            "    suiteId: abcdef123456\n    feature: browser.feature\n")
        self.feature = self.requirement / "browser.feature"
        self.feature.write_bytes(b"Feature: Test\r\n  Scenario: Test\r\n    Given a page\r\n    Then it is visible [CHECKPOINT]\r\n")
        self.commit()

    def commit(self):
        subprocess.run(["git", "add", "project"], check=True)
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "test"], check=True)

    def pack(self):
        return self.module["pack"]("example/application-test-project", pathlib.Path("artifacts"))

    def test_exact_bytes_and_checkpoint_normalization(self):
        artifact = self.pack()
        with zipfile.ZipFile(artifact) as package:
            manifest = json.loads(package.read("specifications/manifest.json"))
            canonical = self.feature.read_bytes()
            self.assertEqual(canonical, package.read(str(self.feature)))
            self.assertEqual(canonical, package.read("specifications/abcdef123456.canonical.feature"))
            executable = package.read("specifications/abcdef123456.feature")
            self.assertIn(b"@ao-visual-checkpoint\n", executable)
            self.assertNotIn(b"[CHECKPOINT]", executable)
            self.assertEqual(hashlib.sha256(canonical).hexdigest(), manifest["suites"][0]["sha256"])
            self.assertEqual(hashlib.sha256(executable).hexdigest(), manifest["suites"][0]["executableSha256"])
            self.assertTrue(all(hashlib.sha256(package.read(path)).hexdigest() == digest for path, digest in manifest["files"].items()))
        previous = artifact.read_bytes()
        self.assertEqual(previous, self.pack().read_bytes())
        pathlib.Path("project/vision.yaml").write_text("vision: {name: changed}\n")
        self.commit()
        second = self.pack()
        self.assertNotEqual(artifact.name, second.name)
        with zipfile.ZipFile(second) as package:
            self.assertEqual(manifest["suites"], json.loads(package.read("specifications/manifest.json"))["suites"])

    def test_reject_symlink(self):
        pathlib.Path("project/link").symlink_to("vision.yaml")
        self.commit()
        with self.assertRaisesRegex(ValueError, "Not a regular Git file"):
            self.pack()

    def test_reject_duplicate_suite(self):
        path = self.requirement.parent / "APP-002-demo"
        path.mkdir()
        path.joinpath("requirement.yaml").write_bytes(self.requirement.joinpath("requirement.yaml").read_bytes())
        path.joinpath("browser.feature").write_bytes(self.feature.read_bytes())
        self.commit()
        with self.assertRaisesRegex(ValueError, "Duplicate suite ID"):
            self.pack()


if __name__ == "__main__":
    unittest.main()
