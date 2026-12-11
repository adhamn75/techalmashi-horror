# techalmashi-horror
Free image renderer for the horror Shorts. Edit `horror/stills.json` and push: the workflow renders every missing shot into `public/horror/<episode>/stills/`.
Public on purpose (unlimited free Actions minutes). Keep tokens, keys and private files out of this repository.

## Style lab (`style/`)
Every Monday `Style lab` finds the most-viewed Shorts per niche (`style/niches.json`), measures their editing
(cuts, zooms, look, loudness, words per second, transcript) and rebuilds `style/TARGETS.md`. Only numbers and
small reference frames are kept; nothing from those videos goes into ours. Run it by hand with a URL to study one video.
