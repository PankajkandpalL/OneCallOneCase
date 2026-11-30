import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx

from backend import location


class LocationLookupTests(unittest.IsolatedAsyncioTestCase):
    async def test_address_lookup_is_explicit_and_maps_address_components(self):
        def provider(request):
            self.assertEqual(request.url.host, "api.geoapify.com")
            self.assertEqual(request.url.params["lat"], "23.18")
            self.assertEqual(request.url.params["lon"], "75.77")
            return httpx.Response(200, json={"results": [{
                "city": "Ujjain", "suburb": "Mahakal area", "street": "Example Road", "postcode": "456006",
                "datasource": {"attribution": "© OpenStreetMap contributors"},
            }]})

        client = httpx.AsyncClient(transport=httpx.MockTransport(provider))
        with patch.object(location, "geocoding_key", return_value="test-key"), \
                patch.object(location, "find_ward", return_value=None), \
                patch.object(location.httpx, "AsyncClient", return_value=client) as connection:
            idle = await location.lookup_location(location.LocationLookup(latitude=23.18, longitude=75.77))
            connection.assert_not_called()
            self.assertEqual(idle["fields"], {})
            answer = await location.lookup_location(location.LocationLookup(
                latitude=23.18, longitude=75.77, look_up_address=True,
            ))
            self.assertEqual(answer["fields"], {
                "city": "Ujjain", "locality": "Mahakal area", "street": "Example Road", "pin": "456006",
            })
            self.assertEqual(answer["attribution"], "© OpenStreetMap contributors")

    async def test_provider_failure_still_returns_a_matching_ward(self):
        client = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(503)))
        with patch.object(location, "geocoding_key", return_value="test-key"), \
                patch.object(location, "find_ward", return_value="7"), \
                patch.object(location.httpx, "AsyncClient", return_value=client):
            answer = await location.lookup_location(location.LocationLookup(
                latitude=23.18, longitude=75.77, look_up_address=True,
            ))
        self.assertEqual(answer["fields"], {"ward": "7"})
        self.assertTrue(answer["address_unavailable"])

    def test_ward_lookup_handles_shared_boundaries_and_locations_outside_the_dataset(self):
        def polygon(label, west, east):
            return {"type": "Feature", "properties": {"ward": label}, "geometry": {
                "type": "Polygon", "coordinates": [
                    [[west, 23], [east, 23], [east, 24], [west, 24], [west, 23]],
                ],
            }}

        with tempfile.TemporaryDirectory() as root:
            boundary_file = Path(root) / "wards.geojson"
            boundary_file.write_text(json.dumps({
                "type": "FeatureCollection", "features": [polygon("7", 75, 76), polygon("8", 76, 77)],
            }), encoding="utf-8")
            with patch.object(location, "WARD_FILE", boundary_file):
                self.assertEqual(location.find_ward(23.5, 75.5), "7")
                self.assertEqual(location.find_ward(23.5, 76.5), "8")
                self.assertIsNone(location.find_ward(23.5, 76))
                self.assertIsNone(location.find_ward(23.5, 78))


if __name__ == "__main__":
    unittest.main()
