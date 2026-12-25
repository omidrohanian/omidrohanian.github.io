# Website SEO

Quarto automatically runs `_scripts/seo.py` after rendering. The script uses the Python standard library (Python 3.9+); no package installation is needed.

Normal publishing workflow:

```sh
quarto render
python3 _scripts/seo.py --check
git status
# Stage the intended source changes and the generated docs/ files.
git add docs/
git commit -m "Update website"
git push
```

To repair already rendered output without rerunning notebooks:

```sh
python3 _scripts/seo.py
python3 _scripts/seo.py --check
```

Run the regression tests from the project root:

```sh
python3 -m unittest discover -s _scripts -p 'test_seo.py'
```

The script uses the Quarto-generated sitemap as the list of public pages. It normalises directory URLs, sets page-specific canonical and social metadata, supplies descriptions, adds BlogPosting metadata where appropriate and aligns internal HTML links. Existing sitemap last-modified timestamps, page content, media and the navigation branding are preserved. For a domain migration, update both `website.site-url` in `_quarto.yml` and `SITE` in the script.

The `--check` command fails if the generated pages need another SEO pass or a listed URL is invalid. Google can still decide independently whether and when to crawl or index these pages.
