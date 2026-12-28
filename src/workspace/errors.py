from src.preprocessing.cleaning import DataValidationError


class ChoiceNeeded(DataValidationError):
    """The file can be read in ways that give different numbers, so the user must choose."""

    def __init__(self, message: str, option: str, choices: list[str]):
        super().__init__(message)
        self.option = option
        self.choices = choices
