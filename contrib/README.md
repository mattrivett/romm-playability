The pushing token lacks GitHub's `workflow` scope, so the CI file can't be
committed by the pipeline. To enable the weekly source-canary (detects
compat-source format drift using zero RomM access):

  mkdir -p .github/workflows
  cp contrib/source-canary.yml.example .github/workflows/source-canary.yml
  git add .github/workflows && git commit -m "add source canary" && git push

…or paste the file into the repo via github.com → Add file → Commit directly.
