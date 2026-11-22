"""factory_boy factories. One per model (SPEC.md §11). Synthetic data only."""

from factory.declarations import Sequence
from factory.django import DjangoModelFactory, Password
from factory.faker import Faker

from apps.core.models import User

DEFAULT_TEST_PASSWORD = "test-password-123"


class UserFactory(DjangoModelFactory[User]):
    class Meta:
        model = User
        skip_postgeneration_save = True

    # example.org is reserved for documentation, so these never reach a real mailbox.
    email = Sequence(lambda n: f"user{n}@example.org")
    full_name = Faker("name")
    password = Password(DEFAULT_TEST_PASSWORD)
