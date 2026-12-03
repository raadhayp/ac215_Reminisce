/** The heading block at the top of every view: a title and a plain sentence or two. */
export function PageHeader({ title, children }) {
  return (
    <header className="page-head">
      <div className="page-head__text">
        <h2>{title}</h2>
        {children && <div className="page-head__lede">{children}</div>}
      </div>
    </header>
  )
}
