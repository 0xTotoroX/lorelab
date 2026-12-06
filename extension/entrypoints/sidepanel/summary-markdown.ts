import MarkdownIt from 'markdown-it';

const renderer = new MarkdownIt({ html: false, linkify: false })
  .disable(['link', 'autolink', 'image']);

export function renderSummaryMarkdown(markdown: string): DocumentFragment {
  const template = document.createElement('template');
  template.innerHTML = renderer.render(markdown);
  return template.content;
}
