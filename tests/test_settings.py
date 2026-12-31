"""The config of the buckets of a histogram."""

import io
import math
import typing as t
import unittest

from ingots.defaults.settings.configs import Configs
from ingots.testing import ProjectFixture, ProjectTestCase

from ingot_otel import OTelBucketsConfig

from .metrics_fixtures import ShopConfigs, SizedProject


class BucketConfigs(Configs):
    BUCKETS = OTelBucketsConfig((1, 10, 100))


class DefaultTestCase(unittest.TestCase):
    def test_the_value_is_a_tuple_of_floats(self) -> None:
        config = OTelBucketsConfig((1, 10, 100))

        self.assertEqual(config.default, (1.0, 10.0, 100.0))
        self.assertIsInstance(config.default, tuple)
        for bound in config.default:
            self.assertIs(type(bound), float)

    def test_a_default_of_another_type_raises_type_error(self) -> None:
        wrong: dict[str, t.Any] = {
            "a str": "1,10",
            "a str item": ("1", 10),
            "a bool": (True, 5),
            "none": None,
            "a number": 5,
            "a set": {1, 10},
        }
        for what, default in wrong.items():
            with self.subTest(what):
                with self.assertRaises(TypeError):
                    OTelBucketsConfig(default)

    def test_a_default_empty_unordered_or_not_finite_raises_value_error(self) -> None:
        wrong: dict[str, tuple[float, ...]] = {
            "empty": (),
            "descending": (10, 1),
            "equal": (5, 5),
            "nan": (1, math.nan),
            "inf": (1, math.inf),
            "minus inf": (-math.inf, 1),
            "too large for a float": (1, 10**400),
        }
        for what, default in wrong.items():
            with self.subTest(what):
                with self.assertRaises(ValueError):
                    OTelBucketsConfig(default)


class ValidateTestCase(unittest.TestCase):
    def test_a_good_value_is_accepted(self) -> None:
        BucketConfigs.BUCKETS.validate((0.5, 1.5, 10.0))

    def test_a_wrong_value_raises_naming_the_config(self) -> None:
        wrong: dict[str, tuple[type[Exception], t.Any]] = {
            "not a tuple": (TypeError, "1,10"),
            "a list": (TypeError, [1.0, 10.0]),
            "a str item": (TypeError, ("1", 10.0)),
            "a bool": (TypeError, (True, 5.0)),
            "empty": (ValueError, ()),
            "descending": (ValueError, (10.0, 1.0)),
            "nan": (ValueError, (1.0, math.nan)),
            "inf": (ValueError, (1.0, math.inf)),
        }
        for what, (error, value) in wrong.items():
            with self.subTest(what):
                with self.assertRaises(error) as raised:
                    BucketConfigs.BUCKETS.validate(value)

                self.assertIn("BUCKETS", str(raised.exception))


class DeserializeTestCase(unittest.TestCase):
    def test_a_string_of_numbers_with_commas_is_taken(self) -> None:
        samples = {
            "10,100": (10.0, 100.0),
            " 10 , 100 ": (10.0, 100.0),
            "0.5,1.5,10": (0.5, 1.5, 10.0),
            "7": (7.0,),
        }
        for data, expected in samples.items():
            with self.subTest(data):
                value = BucketConfigs.BUCKETS.deserialize(data)

                self.assertEqual(value, expected)
                self.assertIsInstance(value, tuple)
                for bound in value:
                    self.assertIs(type(bound), float)

    def test_a_json_array_is_taken_with_spaces_allowed(self) -> None:
        samples = {
            "[10, 100]": (10.0, 100.0),
            "[10,100]": (10.0, 100.0),
            "  [ 10 , 100 ]  ": (10.0, 100.0),
            "[0.5, 2]": (0.5, 2.0),
        }
        for data, expected in samples.items():
            with self.subTest(data):
                self.assertEqual(BucketConfigs.BUCKETS.deserialize(data), expected)

    def test_a_list_of_numbers_of_a_file_is_taken(self) -> None:
        value = BucketConfigs.BUCKETS.deserialize([10, 100.5])

        self.assertEqual(value, (10.0, 100.5))
        self.assertIsInstance(value, tuple)

    def test_what_is_no_number_raises_type_error_naming_the_config(self) -> None:
        wrong: dict[str, t.Any] = {
            "a list of str": ["1", 2],
            "a list with a bool": [True, 2],
            "a json array with a bool": "[true, 2]",
            "a json array of str": '["1", 2]',
            "a number": 5,
            "none": None,
        }
        for what, data in wrong.items():
            with self.subTest(what):
                with self.assertRaises(TypeError) as raised:
                    BucketConfigs.BUCKETS.deserialize(data)

                self.assertIn("BUCKETS", str(raised.exception))

    def test_what_does_not_make_bounds_raises_value_error_naming_the_config(
        self,
    ) -> None:
        wrong: tuple[t.Any, ...] = (
            "",
            "abc",
            "10,abc",
            "10,,100",
            "[10, 100",
            "[]",
            "100,10",
            "10,10",
            "[100, 10]",
            "1,nan",
            "1,inf",
            "[1, 1e999]",
            f"[1, {10**400}]",
            [1, 10**400],
            [],
            [100, 10],
        )
        for data in wrong:
            with self.subTest(data=data):
                with self.assertRaises(ValueError) as raised:
                    BucketConfigs.BUCKETS.deserialize(data)

                self.assertIn("BUCKETS", str(raised.exception))


class PrintedTestCase(unittest.TestCase):
    def test_what_is_formatted_is_taken_back_as_it_is(self) -> None:
        config = BucketConfigs.BUCKETS
        values = [
            (1.0, 10.0, 100.0),
            (0.005, 0.5, 2.5),
            (1e-07, 0.001, 1e16),
            (-5.0, 0.0, 5.0),
            (0.1,),
            (1234567.5, 7654321.25),
        ]
        for value in values:
            with self.subTest(value=value):
                self.assertEqual(config.deserialize(config.format_value(value)), value)


class SettingsListTestCase(ProjectTestCase):
    project = ProjectFixture(
        SizedProject, configs={"SHOP_PAYMENT_AMOUNT_BUCKETS": "0.5,5"}
    )

    def test_whole_numbers_are_printed_without_a_fraction(self) -> None:
        self.assertEqual(BucketConfigs.BUCKETS.format_value((10.0, 100.0)), "10,100")

    async def test_the_line_of_settings_list_is_taken_back(self) -> None:
        out = io.StringIO()
        self.project.settings.print_configs(out)

        lines = {
            name: value
            for name, _, value in (
                line.partition(" = ") for line in out.getvalue().splitlines()
            )
        }
        config = ShopConfigs.SHOP_PAYMENT_AMOUNT_BUCKETS
        printed = lines["SHOP_PAYMENT_AMOUNT_BUCKETS"]
        self.assertEqual(printed, "0.5,5")
        self.assertEqual(config.deserialize(printed), (0.5, 5.0))
        self.assertEqual(
            self.project.settings.configs.SHOP_PAYMENT_AMOUNT_BUCKETS, (0.5, 5.0)
        )
