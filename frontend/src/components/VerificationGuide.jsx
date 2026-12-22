export default function VerificationGuide() {
  return (
    <section className="diagnostics-panel" aria-labelledby="diag-heading">
      <div className="diag-header"><div><p className="eyebrow">BEFORE YOU SHARE</p><h2 id="diag-heading">A little context goes a long way.</h2></div></div>
      <div className="diag-grid">
        <div className="diag-card"><h3>Look at the original source</h3><p>Check who published the story, when it was written, and whether it links to evidence. Read beyond the headline.</p></div>
        <div className="diag-card"><h3>Find independent coverage</h3><p>See whether other reliable outlets report the same claim. Use the links in your report to explore coverage yourself.</p></div>
        <div className="diag-card"><h3>Understand your result</h3><p>REAL and FAKE are automated predictions based on writing patterns. A high score does not prove a story is true or false.</p></div>
        <div className="diag-card"><h3>Keep the bigger picture in view</h3><p>Confident language can be misleading, and accurate reporting can sound dramatic. Treat your report as a prompt to investigate further.</p></div>
      </div>
    </section>
  )
}
