# Building pages

- You were handed a brief, so you are the builder: build the page yourself. The design is yours, made for this content.
- Pages translate agent info-dumps for humans, so build them **picture-first**: numbers become charts, processes and architecture become diagrams, comparisons become side-by-side visuals. Keep prose for what can't be drawn.
- Eagerly import visualization libraries from a CDN: Chart.js or ECharts for data, D3 for custom visuals, Mermaid for flows, Three.js for spatial or 3D concepts, GSAP for motion. A library that makes the page more visual is always worth its import.
- Pages are **dark mode by default**: dark ground, light ink, `color-scheme: dark`, and they stay dark even when the viewer's theme or `prefers-color-scheme` is light.
- You are done when every item in the brief is on the page and you have rendered the page at desktop and phone width, looked at it, and fixed what you saw. Chrome is installed as `google-chrome` and runs headless.
