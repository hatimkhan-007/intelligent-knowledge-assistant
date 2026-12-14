import { Link } from "react-router-dom";
import Logo from "./Logo";

export default function AuthShell({ title, subtitle, children, footer }) {
  return (
    <div className="grid min-h-full lg:grid-cols-[1.05fr_1fr]">
      {/* Brand panel: the mark, oversized and cropped, is the one big gesture */}
      <aside className="relative hidden overflow-hidden bg-ink-deep lg:block">
        <Logo size={760} mode="assemble" className="absolute -bottom-40 -left-44 text-white/[0.07]" title="" />
        <div className="relative flex h-full flex-col justify-between p-12 xl:p-16">
          <Link to="/" className="flex items-center gap-3" aria-label="Lohanis home">
            <Logo size={38} />
            <span className="font-display text-lg font-semibold">Knowledge Assistant</span>
          </Link>
          <div className="max-w-md">
            <h2 className="font-display text-5xl font-semibold leading-[1.05]">
              Ask once.
              <br />
              Get the page it came from.
            </h2>
            <p className="mt-5 text-lg text-mist">
              Answers are drawn only from your own PDFs and text files, with the source and page beside every reply.
            </p>
          </div>
          <p className="text-sm text-faint">Lohanis Knowledge Assistant</p>
        </div>
      </aside>

      <main className="flex items-center justify-center px-5 py-10 sm:px-10">
        <div className="w-full max-w-[26rem]">
          <Link to="/" className="mb-10 flex items-center gap-3 lg:hidden" aria-label="Lohanis home">
            <Logo size={34} mode="assemble" />
            <span className="font-display text-lg font-semibold">Knowledge Assistant</span>
          </Link>
          <h1 className="font-display text-4xl font-semibold">{title}</h1>
          {subtitle && <p className="mt-2 text-mist">{subtitle}</p>}
          <div className="mt-8">{children}</div>
          {footer && <div className="mt-8 text-sm text-mist">{footer}</div>}
        </div>
      </main>
    </div>
  );
}
