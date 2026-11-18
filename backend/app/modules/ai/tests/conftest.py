"""Live provider traffic requires an explicit pytest option."""


def pytest_addoption(parser):
    parser.addoption(
        "--run-live-gemini",
        action="store_true",
        default=False,
        help="Run the billable Gemini contract test using explicit environment credentials",
    )
    parser.addoption(
        "--run-live-jev",
        action="store_true",
        default=False,
        help="Run the billable TypeSafe JEV contract test using explicit environment credentials",
    )
