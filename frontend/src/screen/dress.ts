// The style of the screen, which comes with its code. A <style> would be refused: the policy
// of the page (nginx/default.conf.template) lets in no style that is written in the page. A
// sheet made by a script that runs is let in, for the script itself was.

// The answer takes it away.
export function dress(css: string): () => void {
  const sheet = new CSSStyleSheet()
  sheet.replaceSync(css)
  document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet]
  return () => {
    document.adoptedStyleSheets = document.adoptedStyleSheets.filter((each) => each !== sheet)
  }
}
