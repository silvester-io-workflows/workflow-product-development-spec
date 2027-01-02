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
        pathlib.Path("project/vision.yaml").write_text("vision: {description: demo}\n")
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
        pathlib.Path("project/vision.yaml").write_text("vision: {description: changed}\n")
        self.commit()
        second = self.pack()
        self.assertNotEqual(artifact.name, second.name)
        with zipfile.ZipFile(second) as package:
            self.assertEqual(manifest["suites"], json.loads(package.read("specifications/manifest.json"))["suites"])

    def write_ruleset(self, tags="@rule-answer", second_tags="@rule-refuse", extra_rule=None):
        rules = {"answer": "Answers reach the requester.", "refuse": "Refusals reach the requester."}
        if extra_rule is not None:
            rules["missing"] = extra_rule
        self.requirement.joinpath("requirement.yaml").write_text(yaml.safe_dump({
            "id": "APP-001",
            "assurances": [{"name": "behavior.ruleset", "parameters": {
                "rulesetId": "123456abcdef", "rules": rules,
                "suites": [{"suiteId": "abcdef123456", "feature": "browser.feature"},
                           {"suiteId": "abcdef123457", "feature": "refuse.feature"}]
            }}]
        }))
        self.feature.write_text(f"Feature: Answer\n  {tags}\n  Scenario: Answer\n    Given a request\n    Then it is answered\n")
        self.requirement.joinpath("refuse.feature").write_text(f"Feature: Refuse\n  {second_tags}\n  Scenario: Refuse\n    Given a request\n    Then it is refused\n")
        self.commit()

    def test_ruleset_packages_all_nested_suites(self):
        self.write_ruleset()
        with zipfile.ZipFile(self.pack()) as package:
            manifest = json.loads(package.read("specifications/manifest.json"))
            self.assertEqual(["abcdef123456", "abcdef123457"], [suite["id"] for suite in manifest["suites"]])
            self.assertIn(b"@rule-answer", package.read("specifications/abcdef123456.feature"))
            self.assertIn(b"@rule-refuse", package.read("specifications/abcdef123457.feature"))

    def test_ruleset_rejects_unknown_rule(self):
        self.write_ruleset(tags="@rule-unknown")
        with self.assertRaisesRegex(ValueError, "unknown rules"):
            self.pack()

    def test_ruleset_rejects_untagged_scenario(self):
        self.write_ruleset(tags="@other")
        with self.assertRaisesRegex(ValueError, "no @rule-"):
            self.pack()

    def test_ruleset_rejects_uncovered_rule(self):
        self.write_ruleset(extra_rule="This rule must be covered.")
        with self.assertRaisesRegex(ValueError, "uncovered rules"):
            self.pack()

    def test_ruleset_rejects_duplicate_nested_suite(self):
        self.write_ruleset()
        requirement = self.requirement / "requirement.yaml"
        contents = yaml.safe_load(requirement.read_text())
        contents["assurances"].append({"name": "behavior.gherkin", "parameters": {
            "suiteId": "abcdef123456", "feature": "browser.feature"}})
        requirement.write_text(yaml.safe_dump(contents))
        self.commit()
        with self.assertRaisesRegex(ValueError, "Duplicate suite ID"):
            self.pack()

    def test_reject_symlink(self):
        pathlib.Path("project/link").symlink_to("vision.yaml")
        self.commit()
        with self.assertRaisesRegex(ValueError, "Not a regular Git file"):
            self.pack()

    def test_reject_invalid_gherkin(self):
        self.feature.write_text("Feature: Test\n  Then invalid outside a scenario\n")
        self.commit()
        with self.assertRaisesRegex(ValueError, "executable scenario"):
            self.pack()

    def test_reject_missing_resource_reference(self):
        with self.requirement.joinpath("requirement.yaml").open("a") as requirement:
            requirement.write("resource: missing\n")
        self.commit()
        with self.assertRaisesRegex(ValueError, "unknown resource"):
            self.pack()

    def test_reject_duplicate_yaml_keys(self):
        with self.requirement.joinpath("requirement.yaml").open("a") as requirement:
            requirement.write("id: APP-001\n")
        self.commit()
        with self.assertRaisesRegex(ValueError, "unique strings"):
            self.pack()

    def test_reject_unreferenced_feature(self):
        self.requirement.joinpath("orphan.feature").write_bytes(self.feature.read_bytes())
        self.commit()
        with self.assertRaisesRegex(ValueError, "Unreferenced canonical feature"):
            self.pack()

    def test_accept_unknown_assurance_contract(self):
        with self.requirement.joinpath("requirement.yaml").open("a") as requirement:
            requirement.write("- name: entirely.new-assurance\n  parameters: {someUnknownParameter: true}\n")
        self.commit()
        self.assertTrue(self.pack().exists())

    def test_accept_sub_feature_directories(self):
        nested = pathlib.Path("project/requirements/test/sub_feature/deep_feature/APP-002-nested")
        nested.mkdir(parents=True)
        nested.joinpath("requirement.yaml").write_text("id: APP-002\n")
        self.commit()
        self.assertTrue(self.pack().exists())

    def test_accept_numbered_sub_feature_directories(self):
        nested = pathlib.Path("project/requirements/test/01_numbered/02_deep_feature/APP-002-nested")
        nested.mkdir(parents=True)
        nested.joinpath("requirement.yaml").write_text("id: APP-002\n")
        self.commit()
        self.assertTrue(self.pack().exists())

    def test_reject_invalid_sub_feature_directory(self):
        nested = pathlib.Path("project/requirements/test/Sub-Feature/APP-002-nested")
        nested.mkdir(parents=True)
        nested.joinpath("requirement.yaml").write_text("id: APP-002\n")
        self.commit()
        with self.assertRaisesRegex(ValueError, "lowercase snake_case"):
            self.pack()

    def test_reject_requirement_without_domain(self):
        flat = pathlib.Path("project/requirements/APP-002-flat")
        flat.mkdir(parents=True)
        flat.joinpath("requirement.yaml").write_text("id: APP-002\n")
        self.commit()
        with self.assertRaisesRegex(ValueError, "expected project/requirements"):
            self.pack()

    def test_reject_duplicate_suite(self):
        path = self.requirement.parent / "APP-002-demo"
        path.mkdir()
        path.joinpath("requirement.yaml").write_text(self.requirement.joinpath("requirement.yaml").read_text().replace("APP-001", "APP-002"))
        path.joinpath("browser.feature").write_bytes(self.feature.read_bytes())
        self.commit()
        with self.assertRaisesRegex(ValueError, "Duplicate suite ID"):
            self.pack()

    def test_accept_assurance_repair_policy(self):
        pathlib.Path("project/assurance-repair.yaml").write_text(
            "assuranceRepair:\n  enabled: true\n  maxRepairAttemptsPerRevision: 2\n"
            "  repairableClassifications:\n  - sandbox-startup\n  - workspace-provisioning\n")
        self.commit()
        self.assertTrue(self.pack().exists())

    def test_reject_unknown_assurance_repair_classification(self):
        pathlib.Path("project/assurance-repair.yaml").write_text(
            "assuranceRepair:\n  enabled: true\n  repairableClassifications:\n  - registry-quota\n")
        self.commit()
        with self.assertRaisesRegex(ValueError, "unknown assuranceRepair classification"):
            self.pack()

    def test_reject_duplicate_assurance_repair_declaration(self):
        pathlib.Path("project/assurance-repair.yaml").write_text("assuranceRepair:\n  enabled: true\n")
        pathlib.Path("project/policy.yaml").write_text("assuranceRepair:\n  enabled: true\n")
        self.commit()
        with self.assertRaisesRegex(ValueError, "assuranceRepair must be declared once"):
            self.pack()

    def test_reject_out_of_range_assurance_repair_budget(self):
        pathlib.Path("project/assurance-repair.yaml").write_text(
            "assuranceRepair:\n  enabled: true\n  maxRepairAttemptsPerRevision: 11\n")
        self.commit()
        with self.assertRaisesRegex(ValueError, "between 1 and 10"):
            self.pack()


if __name__ == "__main__":
    unittest.main()
