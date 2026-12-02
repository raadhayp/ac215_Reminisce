/** The heading block at the top of every view: a title, a plain sentence or two, optional actions. */
export function PageHeader({ title, children, actions }) {
  return (
    <header className="page-head">
      <div className="page-head__text">
        <h2>{title}</h2>
        {children && <div className="page-head__lede">{children}</div>}
      </div>
      {actions && <div className="page-head__actions">{actions}</div>}
    </header>
  )
}
