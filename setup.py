from setuptools import setup, find_packages

setup(
    name="lead-finder",
    version="1.0.0",
    description="Business Outreach Lead Finder — Restaurants & Cafes Edition",
    packages=find_packages(),
    python_requires=">=3.10",
    install_requires=[
        "requests>=2.32.0",
        "click>=8.1.0",
        "pyyaml>=6.0.0",
        "tqdm>=4.66.0",
        "phonenumbers>=8.13.0",
    ],
    entry_points={
        "console_scripts": [
            "lead-finder=lead_finder.cli:main",
        ],
    },
)
