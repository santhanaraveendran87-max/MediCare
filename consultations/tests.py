from datetime import timedelta
from django.test import SimpleTestCase
from django.utils import timezone
from .serializers import ConsultationInputSerializer


class ConsultationInputTests(SimpleTestCase):

    # Common valid input
    def setUp(self):

        self.data = {
            "symptoms": "Fever and headache",
            "diagnosis": "Viral infection",
            "notes": "Patient advised to rest",
            "follow_up_date": timezone.localdate() + timedelta(days=7)
        }

    # Test valid consultation
    def test_valid_consultation(self):

        serializer = ConsultationInputSerializer(data=self.data)

        self.assertTrue(serializer.is_valid())


    # Test missing symptoms
    def test_missing_symptoms(self):

        self.data.pop("symptoms")

        serializer = ConsultationInputSerializer(data=self.data)

        self.assertFalse(serializer.is_valid())
        self.assertIn("symptoms", serializer.errors)


    # Test empty symptoms
    def test_empty_symptoms(self):

        self.data["symptoms"] = ""

        serializer = ConsultationInputSerializer(data=self.data)

        self.assertFalse(serializer.is_valid())
        self.assertIn("symptoms", serializer.errors)


    # Test whitespace-only symptoms
    def test_whitespace_symptoms(self):

        self.data["symptoms"] = "   "

        serializer = ConsultationInputSerializer(data=self.data)

        self.assertFalse(serializer.is_valid())
        self.assertIn("symptoms", serializer.errors)


    # Test missing diagnosis
    def test_missing_diagnosis(self):

        self.data.pop("diagnosis")

        serializer = ConsultationInputSerializer(data=self.data)

        self.assertFalse(serializer.is_valid())
        self.assertIn("diagnosis", serializer.errors)


    # Test empty diagnosis
    def test_empty_diagnosis(self):

        self.data["diagnosis"] = ""

        serializer = ConsultationInputSerializer(data=self.data)

        self.assertFalse(serializer.is_valid())
        self.assertIn("diagnosis", serializer.errors)


    # Test past follow-up date
    def test_past_follow_up_date(self):

        self.data["follow_up_date"] = (
            timezone.localdate() - timedelta(days=1)
        )

        serializer = ConsultationInputSerializer(data=self.data)

        self.assertFalse(serializer.is_valid())
        self.assertIn("follow_up_date", serializer.errors)


    # Test future follow-up date
    def test_future_follow_up_date(self):

        self.data["follow_up_date"] = (
            timezone.localdate() + timedelta(days=10)
        )

        serializer = ConsultationInputSerializer(data=self.data)

        self.assertTrue(serializer.is_valid())


    # Test today's follow-up date
    def test_today_follow_up_date(self):

        self.data["follow_up_date"] = timezone.localdate()

        serializer = ConsultationInputSerializer(data=self.data)

        self.assertTrue(serializer.is_valid())


    # Test invalid date format
    def test_invalid_date_format(self):

        self.data["follow_up_date"] = "invalid-date"

        serializer = ConsultationInputSerializer(data=self.data)

        self.assertFalse(serializer.is_valid())
        self.assertIn("follow_up_date", serializer.errors)


    # Test optional fields
    def test_optional_fields(self):

        self.data.pop("notes")
        self.data.pop("follow_up_date")

        serializer = ConsultationInputSerializer(data=self.data)

        self.assertTrue(serializer.is_valid())

        self.assertEqual(
            serializer.validated_data["notes"], ""
        )

        self.assertIsNone(
            serializer.validated_data["follow_up_date"]
        )


    # Test null follow-up date
    def test_null_follow_up_date(self):

        self.data["follow_up_date"] = None

        serializer = ConsultationInputSerializer(data=self.data)

        self.assertTrue(serializer.is_valid())

        self.assertIsNone(
            serializer.validated_data["follow_up_date"]
        )