import unittest
from unittest.mock import patch

from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.core.config import CORS_ORIGINS
from app.main import app


class HealthTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.client.close()

    def test_database_health_returns_ok_when_database_is_reachable(self) -> None:
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
        )
        try:
            with patch("app.routes.health.create_database_engine", return_value=engine):
                response = self.client.get("/health")
        finally:
            engine.dispose()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "database": "ok"})

    def test_database_health_hides_connection_error_details(self) -> None:
        with patch(
            "app.routes.health.create_database_engine",
            side_effect=RuntimeError("connection string contains private details"),
        ):
            response = self.client.get("/health")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.json(),
            {"detail": "Database connection unavailable."},
        )
        self.assertNotIn("private details", response.text)

    def test_cors_is_restricted_to_explicit_configured_origins(self) -> None:
        cors = next(
            middleware
            for middleware in app.user_middleware
            if middleware.cls is CORSMiddleware
        )

        self.assertEqual(cors.kwargs["allow_origins"], list(CORS_ORIGINS))
        self.assertFalse(cors.kwargs["allow_credentials"])
        self.assertNotIn("*", cors.kwargs["allow_origins"])


if __name__ == "__main__":
    unittest.main()
