"""Non-negotiable operating constraints for grounded response generation."""

from src.prompt_loader import load_prompt

OPERATING_CONSTRAINTS = load_prompt("enhanced/operating_constraints.txt")
