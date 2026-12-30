# Keeping the page up to date

NocoDB (base Research Management) is the source: `Publications` (Published status, `Public?` and `Published` ticked; `Featured` gives a card), `Career` (`On profile page` and `Published` ticked) and `Profile` (Scholar numbers). Edit there, not in `index.html`, inside the `*_START` and `*_END` markers.

`ops/publish.sh` runs every day from the user timer `profile-page.timer` on the GB10. About, Research, Skills, Software and Teaching are still texts in `index.html`.
