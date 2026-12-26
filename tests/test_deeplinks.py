import unittest

from cana_deeplinks import notion_id, read_route, set_route, matching_saved_popurri

SONG = "42c087a7-0a6c-80dd-95b4-c20c557d984f"
POP = "32d087a7-0a6c-806e-a2f1-e6893a495754"


class EnlacesCanarTests(unittest.TestCase):
    def test_uuid_validation(self):
        self.assertEqual(notion_id(SONG.replace("-", "")), SONG)
        self.assertIsNone(notion_id("../../private"))
        self.assertIsNone(notion_id("a" * 120))
        self.assertIsNone(notion_id(None))

    def test_song_and_popurri_routes(self):
        self.assertEqual(read_route({"canto": SONG}), ("canto", SONG))
        self.assertEqual(read_route({"popurri": POP}), ("popurri", POP))

    def test_ambiguous_or_invalid_routes_are_ignored(self):
        self.assertEqual(read_route({"popurri": POP, "canto": SONG}), (None, None))
        self.assertEqual(read_route({"popurri": "invalid"}), (None, None))
        self.assertEqual(read_route({}), (None, None))

    def test_set_route_replaces_only_our_keys(self):
        params = {"canto": SONG, "theme": "dark"}
        set_route(params, "popurri", POP)
        self.assertEqual(params, {"theme": "dark", "popurri": POP})
        set_route(params)
        self.assertEqual(params, {"theme": "dark"})

    def test_set_route_is_idempotent(self):
        params = {"popurri": POP}
        set_route(params, "popurri", POP)
        self.assertEqual(params, {"popurri": POP})

    def test_popurri_url_only_for_matching_saved_repertoire(self):
        current = {
            "name": "Vigilia", "mode": "Personalizado", "target": "Bm",
            "songs": [{"song_id": SONG, "steps": -1}],
        }
        rows = [{
            "id": POP,
            "data": {"name": "Vigilia", "target": "Bm",
                     "songs": [{"song_id": SONG, "steps": -1}]},
        }]
        self.assertEqual(matching_saved_popurri(current, rows, POP), POP)
        self.assertIsNone(matching_saved_popurri(current, rows, None))
        self.assertIsNone(matching_saved_popurri(current, rows, SONG))

        # Modificaciones temporales no se pueden recuperar desde Notion.
        current["songs"][0]["steps"] = 1
        self.assertIsNone(matching_saved_popurri(current, rows, POP))
        current["songs"][0]["steps"] = -1
        current["name"] = "Vigilia corregida"
        self.assertIsNone(matching_saved_popurri(current, rows, POP))
        current["name"] = "Vigilia"
        current["mode"] = "Unificar tono"
        self.assertIsNone(matching_saved_popurri(current, rows, POP))


if __name__ == "__main__":
    unittest.main()
