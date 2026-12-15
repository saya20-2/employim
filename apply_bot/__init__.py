# employim job-application bot
# -*- coding: utf-8 -*-
""" employim - automated job search, cover-letter generation and application prep.

Pipeline:
  1. scrape job boards (LinkedIn, StepStone, Arbeitnow, Bundesagentur)
  2. filter + classify each posting (technical IT vs. service/retail without education req.)
  3. generate a tailored German cover letter via an OpenAI-compatible LLM endpoint
  4. build a .docx following the naming/style of bewerbungen/*.docx
  5. pick the matching CV configured for each track in the user profile
  6. attempt the application; always leave a per-application folder with a README
"""
__version__ = "0.1.0"
