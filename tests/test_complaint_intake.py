import unittest

from backend.catalog import CATEGORIES
from backend.domain import Draft, InterpretationRequest, interpret, location_ready, spoken_draft


def turn(transcript, draft=None):
    return interpret(InterpretationRequest(transcript=transcript, draft=draft or Draft()))


class ComplaintIntakeTests(unittest.TestCase):
    def test_garbage_in_drain_with_landmark_in_both_scripts(self):
        examples = (
            ("meri aage wali gali mein gali ki naali mein kooda rehta hai aur paas ka nishan hai Mahakaal mandir",
             "Mahakaal mandir"),
            ("मेरी आगे वाली गली में गली की नाली में कूड़ा रहता है और पास का निशान है महाकाल मंदिर।",
             "महाकाल मंदिर"),
            ("gali ki nali me kuda rehta hai aur paas ka nishaan hai Mahakal Mandir", "Mahakal Mandir"),
        )
        for transcript, landmark in examples:
            with self.subTest(landmark=landmark):
                result = turn(transcript)
                draft = result["draft"]
                self.assertEqual(draft.issues, ["drain_debris"])
                self.assertEqual(draft.location.landmark, landmark)
                self.assertFalse(location_ready(draft))
                self.assertFalse(result["repeat"])
                self.assertIn(landmark, result["message"])
                self.assertIn(landmark, spoken_draft(draft))
        self.assertEqual(CATEGORIES["drain_debris"].team, "Drainage")
        self.assertIsNone(CATEGORIES["drain_debris"].id)

    def test_lane_followup_preserves_captured_issue(self):
        draft = turn("naali mein kooda hai, landmark:Mahakaal Mandir")["draft"]
        for reply in ("mandir ke saamne wali gali", "मंदिर के सामने वाली गली", "gali ka naam Shivaji Road hai"):
            with self.subTest(reply=reply):
                result = turn(reply, draft)
                completed = result["draft"]
                self.assertTrue(location_ready(completed))
                self.assertEqual(completed.location.landmark, "Mahakaal Mandir")
                self.assertEqual(completed.issues, ["drain_debris"])
                self.assertFalse(result["repeat"])

    def test_misheard_detail_keeps_draft_and_prompts_for_specific_location(self):
        draft = turn("naali mein kooda hai, landmark is Mahakaal Mandir")["draft"]
        result = turn("kuch samajh nahi aaya", draft)
        self.assertEqual(result["draft"], draft)
        self.assertTrue(result["repeat"])
        self.assertIn("Mahakaal Mandir", result["message"])
        self.assertIn("नाली में कूड़ा", spoken_draft(draft, repeat=True))

    def test_school_demo_still_captures_multiple_issues_and_gate_correction(self):
        draft = turn("Shiv Public School ke peeche kachra pada hai, teen din se naali ka paani bahar aa raha hai, aur streetlight nahi jal rahi.")["draft"]
        self.assertEqual(draft.issues, ["garbage", "overflow", "streetlight"])
        self.assertEqual(draft.details["overflow"].duration, "3 days")
        fixed = turn("Gate 2 nahi, gate 3, gate 4 nahi, gate 5", draft)["draft"]
        self.assertEqual(fixed.gate, 5)
        self.assertEqual(fixed.issues, draft.issues)


if __name__ == "__main__":
    unittest.main()
