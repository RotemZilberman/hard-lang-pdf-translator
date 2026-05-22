from setuptools import setup, find_packages

setup(
    name="technical-pdf-translator",
    version="1.0.0",
    description="Hebrew-optimized technical PDF translation pipeline using Google Translate",
    author="Rotem Zilberman",
    license="MIT",
    packages=find_packages(),
    python_requires=">=3.8",
    install_requires=[
        "PyMuPDF>=1.23.0",
        "httpx>=0.24.0",
    ],
    extras_require={
        "dev": [
            "pytest>=7.0",
            "black>=22.0",
            "isort>=5.0",
            "flake8>=5.0",
            "mypy>=0.990",
        ],
    },
    entry_points={
        "console_scripts": [
            "pdf-translate=technical_pdf_translate:main",
        ],
    },
    classifiers=[
        "Development Status :: 4 - Beta",
        "Intended Audience :: Developers",
        "License :: OSI Approved :: MIT License",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.8",
        "Programming Language :: Python :: 3.9",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Natural Language :: Hebrew",
        "Topic :: Office/Business",
        "Topic :: Text Processing",
    ],
    keywords="pdf translation hebrew google-translate technical documentation",
    url="https://github.com/yourusername/technical-pdf-translator",
    project_urls={
        "Bug Reports": "https://github.com/yourusername/technical-pdf-translator/issues",
        "Source": "https://github.com/yourusername/technical-pdf-translator",
    },
)
