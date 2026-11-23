"""factory_boy factories. One per model (SPEC.md §11). Synthetic data only."""

import copy

from factory.declarations import LazyFunction, Sequence
from factory.django import DjangoModelFactory, Password
from factory.faker import Faker

from apps.core.demo_data import KENYA
from apps.core.models import Programme, User

DEFAULT_TEST_PASSWORD = "test-password-123"


def _letters(n: int) -> str:
    """Three capital letters, different for each n (AAA, AAB, …), for unique code prefixes."""
    return "".join(chr(65 + (n // 26**i) % 26) for i in (2, 1, 0))


class UserFactory(DjangoModelFactory[User]):
    class Meta:
        model = User
        skip_postgeneration_save = True

    # example.org is reserved for documentation, so these never reach a real mailbox.
    email = Sequence(lambda n: f"user{n}@example.org")
    full_name = Faker("name")
    password = Password(DEFAULT_TEST_PASSWORD)


class ProgrammeFactory(DjangoModelFactory[Programme]):
    """A Kenya-shaped programme with unique codes. Pass demo_data.KADUNA fields for Kaduna."""

    class Meta:
        model = Programme

    name = Sequence(lambda n: f"Test programme {n}")
    code = Sequence(lambda n: f"TST-{n}")
    code_prefix = Sequence(_letters)
    country_code = KENYA["country_code"]
    currency = KENYA["currency"]
    timezone = KENYA["timezone"]
    admin_level_names = LazyFunction(lambda: list(KENYA["admin_level_names"]))
    eligibility_questions = LazyFunction(lambda: copy.deepcopy(KENYA["eligibility_questions"]))
