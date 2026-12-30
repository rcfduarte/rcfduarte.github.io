# Keeping the page up to date

NocoDB (base Research Management) is the source. Edit there, not in `index.html` between the `*_START` and `*_END` markers.

| Section | Table | Shown when |
|---|---|---|
| About, research intro | `Page Texts` | always; the text is Markdown (links and emphasis) |
| Research | `Themes` | `Public` and `Published` ticked, `Summary` filled, `Priority` High or Very High |
| Active projects | `Projects` | `Status` In progress, `Type` Research, `Published` ticked |
| Career | `Career` | `On profile page` and `Published` ticked |
| Skills | `Skills` | `Current` ticked |
| Software | `Software` | `On profile page` ticked; other libraries go in the line "Earlier" |
| Teaching | `Teaching` | `On profile page` ticked; the years come from the matching rows in `Events` |
| Publications | `Publications` | `Status` Published or Accepted, `Public?` and `Published` ticked; `Featured` gives a card |
| Citation numbers | `Profile` | Google Scholar; `ops/metrics.py` also refreshes OpenAlex and Semantic Scholar every week |

Web of Science and Scopus refuse automated visits. Type their numbers into `Profile` by hand, with the date.

`publications.bib` is written from the `BibTeX` field of `Publications`. `ops/publish.sh` runs every day from the user timer `profile-page.timer` on the GB10.
