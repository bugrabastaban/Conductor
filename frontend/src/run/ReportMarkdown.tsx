import Markdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";

const components: Components = {
  h1: ({ children }) => <h3>{children}</h3>,
  h2: ({ children }) => <h4>{children}</h4>,
  h3: ({ children }) => <h5>{children}</h5>,
  a: ({ href, children }) => href
    ? <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>
    : <span>{children}</span>,
  table: ({ children }) => <div className="report-table" tabIndex={0} aria-label="Report table"><table>{children}</table></div>,
  pre: ({ children }) => <pre tabIndex={0} aria-label="Report code block">{children}</pre>,
};

export function ReportMarkdown({ text }: { text: string }) {
  return <div className="report-markdown">
    <Markdown remarkPlugins={[remarkGfm]} skipHtml disallowedElements={["img", "input"]} components={components}
      urlTransform={url => /^https?:\/\//i.test(url) ? url : ""}>{text}</Markdown>
  </div>;
}
