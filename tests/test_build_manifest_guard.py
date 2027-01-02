import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_manifest_guard import BuildManifestError, validate_candidate


class BuildManifestGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "GLideN64/src/Graphics").mkdir(parents=True)
        (self.root / "GLideN64/src/Graphics/Existing.cpp").write_text("// existing")
        (self.root / "GLideN64/src/Graphics/Added.cpp").write_text("// added")

    def tearDown(self):
        self.temp.cleanup()

    def test_accepts_balanced_minimal_makefile_edit(self):
        old = "ifeq ($(GLES3),1)\nSOURCES_CXX += $(VIDEODIR_GLIDEN64)/src/Graphics/Existing.cpp\nendif\n"
        new = old.replace("ifeq ($(GLES3),1)", "ifeq ($(GLES3),1) # android")
        validate_candidate("Makefile.common", old, new, self.root)

    def test_accepts_else_if_chain(self):
        content = "ifeq ($(A),1)\nX=1\nelse ifeq ($(B),1)\nX=2\nelse\nX=3\nendif\n"
        validate_candidate("Makefile.common", "", content, self.root)

    def test_rejects_literal_escaped_tabs(self):
        with self.assertRaisesRegex(BuildManifestError, "backslash-t"):
            validate_candidate("Makefile.common", "", "else\\t\n", self.root)

    def test_rejects_unbalanced_else(self):
        with self.assertRaisesRegex(BuildManifestError, "else without"):
            validate_candidate("Makefile.common", "", "else\n", self.root)

    def test_rejects_unterminated_conditional(self):
        with self.assertRaisesRegex(BuildManifestError, "unterminated"):
            validate_candidate("Makefile.common", "", "ifeq ($(X),1)\n", self.root)

    def test_rejects_deleting_existing_source_entry(self):
        old = "SOURCES_CXX += $(VIDEODIR_GLIDEN64)/src/Graphics/Existing.cpp\n"
        with self.assertRaisesRegex(BuildManifestError, "entries were removed"):
            validate_candidate("Makefile.common", old, "", self.root)

    def test_rejects_new_nonexistent_gliden64_source(self):
        old = "SOURCES_CXX += $(VIDEODIR_GLIDEN64)/src/Graphics/Existing.cpp\n"
        new = old + "SOURCES_CXX += $(VIDEODIR_GLIDEN64)/src/Graphics/Missing.cpp\n"
        with self.assertRaisesRegex(BuildManifestError, "does not exist"):
            validate_candidate("Makefile.common", old, new, self.root)

    def test_accepts_new_existing_gliden64_source(self):
        old = "SOURCES_CXX += $(VIDEODIR_GLIDEN64)/src/Graphics/Existing.cpp\n"
        new = old + "SOURCES_CXX += $(VIDEODIR_GLIDEN64)/src/Graphics/Added.cpp\n"
        validate_candidate("Makefile.common", old, new, self.root)


    def test_allows_removing_stale_missing_source_from_broken_manifest(self):
        old = (
            "SOURCES_CXX += $(VIDEODIR_GLIDEN64)/src/Graphics/Missing.cpp\n"
            "else\\t\\t\n"
            + "\n" * 20
        )
        new = "SOURCES_CXX += $(VIDEODIR_GLIDEN64)/src/Graphics/Existing.cpp\n"
        validate_candidate("Makefile.common", old, new, self.root)

    def test_rejects_manifest_edit_for_unrelated_baseline_task(self):
        from build_manifest_guard import validate_task_scope
        with self.assertRaisesRegex(BuildManifestError, "does not explicitly authorize"):
            validate_task_scope("Makefile.common", "Run the existing netplay and viewport tests")

    def test_allows_manifest_edit_for_explicit_build_task(self):
        from build_manifest_guard import validate_task_scope
        validate_task_scope("Makefile.common", "Fix the Makefile.common source list for Android ARM64")

    def test_scope_guard_ignores_non_manifest_files(self):
        from build_manifest_guard import validate_task_scope
        validate_task_scope("netplay/netplay_session.c", "Implement session disconnect handling")


if __name__ == "__main__":
    unittest.main()
