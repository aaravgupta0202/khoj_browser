# Contributing to Khoj Browser

First off, thank you for considering contributing to Khoj Browser! It's people like you that make open-source software such a great community.

## Where do I go from here?

If you've noticed a bug or have a feature request, make sure to check our [Issues](../../issues) to see if someone else has already created a ticket. If not, go ahead and make one!

## Fork & create a branch

If this is something you think you can fix, then fork Khoj Browser and create a branch with a descriptive name.

A good branch name would be (where issue #325 is the ticket you're working on):

```sh
git checkout -b 325-add-dark-mode-toggle
```

## Implementation Guidelines

- **Code Style:** We use standard Python style (PEP 8) for the desktop client and ESLint/Prettier for the mobile app. Please ensure your code follows these standards.
- **Documentation:** If you add a new module or function, write comprehensive docstrings. We use reStructuredText format for Python.
- **Commit Messages:** Use clear, descriptive commit messages.

## Pull Request Process

1. Ensure your code passes any existing tests.
2. Update the README.md with details of changes to the interface, this includes new environment variables, exposed ports, useful file locations and container parameters.
3. Your PR will be reviewed by maintainers. Please be open to feedback and iteration.

Thank you!
