// cookbook.typ - layout only; data comes from book.json
//
// Usage: place next to a book.json and compile with
// `typst compile cookbook.typ`. Recipe entries are pydantic
// Recipe.model_dump(mode="json") output: the template reads the fields
// it needs and ignores the rest.
#let book = json("book.json")

#set page(paper: "a5", margin: 1.6cm, numbering: "1 / 1")
#set text(size: 10pt)
#set heading(numbering: none)

// Whole-number dumps print as floats (300.0); show cooks 300
#let qty(q) = if q == calc.round(q) { int(q) } else { q }

#let card(r) = {
  heading(level: 2, r.name)
  text(size: 9pt, fill: luma(60%))[
    Serves #r.servings
    #if r.prep_time != none [ · Prep #r.prep_time min]
    #if r.cook_time != none [ · Cook #r.cook_time min]
  ]
  v(.4em)
  for c in r.components {
    heading(level: 3, c.name)
    table(
      columns: (1fr, auto),
      stroke: none,
      inset: (y: 3pt),
      ..c.materials.map(i => (i.name, [#qty(i.quantity) #i.unit])).flatten(),
    )
  }
  if r.instructions.len() > 0 {
    heading(level: 3, "Instructions")
    enum(..r.instructions)
  }
}

// Cover
#align(center)[
  #v(3cm)
  #text(24pt, weight: "bold")[#book.title]
  #v(.6em)
  #text(11pt, fill: luma(60%))[#book.subtitle]
  #v(4cm)
  #text(9pt, fill: luma(60%))[#book.footer]
]

#pagebreak()

#outline(title: "Contents", depth: 2)

#pagebreak()

#for (si, section) in book.sections.enumerate() {
  if si > 0 {
    pagebreak()
  }
  heading(level: 1, section.name)
  for r in section.recipes {
    card(r)
  }
}
