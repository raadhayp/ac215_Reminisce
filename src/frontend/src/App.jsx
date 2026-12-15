import { useCallback, useEffect, useState } from "react";
import { api } from "./api.js";
import { useApi } from "./useApi.js";
import { AccountMenu } from "./components/AccountMenu.jsx";
import Footer from "./components/Footer.jsx";
import { Async } from "./components/States.jsx";
import { Icon } from "./components/Icon.jsx";
import { SegmentedControl } from "./components/SegmentedControl.jsx";
import { ToastProvider } from "./components/Toast.jsx";
import UploadTab from "./tabs/UploadTab.jsx";
import ReviewTab from "./tabs/ReviewTab.jsx";
import GraphTab from "./tabs/GraphTab.jsx";
import AskTab from "./tabs/AskTab.jsx";
import SearchTab from "./tabs/SearchTab.jsx";
import SessionTab from "./tabs/SessionTab.jsx";
import ProgressTab from "./tabs/ProgressTab.jsx";
import ScheduleTab from "./tabs/ScheduleTab.jsx";
import { familyLabels } from "./familyLabels";

// The role switch is a view choice, not a permission: both views read the same family's data.
// Who may see a family is decided by the API (signed-in members for private families).
// Each role lists its tabs in order; the first one listed in `home` opens when you switch role.
// A phone shows these as a bottom bar, so keep at most five per role.
const ROLES = [
  {
    id: "family",
    label: "Family",
    home: "graph",
    tabs: ["upload", "review", "graph", "ask", "search"],
  },
  {
    id: "sessions",
    label: "Sessions",
    home: "session",
    tabs: ["session", "progress", "schedule"],
  },
];

const TABS = {
  upload: { label: "Upload", icon: "upload" },
  review: { label: "Review", icon: "review" },
  graph: { label: "Memories", icon: "memories" },
  ask: { label: "Ask", icon: "ask" },
  search: { label: "Search", icon: "search" },
  session: { label: "Session", icon: "session" },
  progress: { label: "Progress", icon: "progress" },
  schedule: { label: "Schedule", icon: "schedule" },
};

function readStored(key, fallback) {
  try {
    return localStorage.getItem(key) ?? fallback;
  } catch {
    return fallback;
  }
}

/** The role a tab belongs to, or null for an unknown tab id. */
const roleOf = (tabId) => ROLES.find((r) => r.tabs.includes(tabId)) || null;

function FamilySwitcher({ families, activeFamily, onChange }) {
  // Loading, error and empty are shown in the main area (see App); the header stays quiet.
  if (!families.data?.length) return null;
  const current = families.data.find((f) => f.id === activeFamily);
  const labels = familyLabels(families.data);
  return (
    <div className="family-switch">
      <div className="family-switch__control">
        <label className="family-switch__label" htmlFor="family-select">
          <Icon name="family" size={20} />
          <span className="sr-only">Family</span>
        </label>
        <select
          id="family-select"
          value={activeFamily}
          onChange={(e) => onChange(e.target.value)}
        >
          {[
            ["Your families", families.data.filter((f) => f.mine)],
            ["Sample families", families.data.filter((f) => !f.mine)],
          ]
            .filter(([, group]) => group.length)
            .map(([label, group]) => (
              <optgroup key={label} label={label}>
                {group.map((f) => (
                  <option key={f.id} value={f.id}>
                    {labels[f.id]}
                  </option>
                ))}
              </optgroup>
            ))}
        </select>
      </div>
      {current && (
        <p className="family-switch__meta">
          Remembering with <strong>{current.focal_person}</strong>,{" "}
          {current.memories} {current.memories === 1 ? "memory" : "memories"}
        </p>
      )}
    </div>
  );
}

export default function App() {
  const loadFamilies = useCallback(() => api.families(), []);
  const families = useApi(loadFamilies);
  // null data (/auth/me answers null) means signed out; the sample families work either way.
  const loadMe = useCallback(() => api.me(), []);
  const me = useApi(loadMe);
  const [familyId, setFamilyId] = useState(() =>
    readStored("reminisce.family", ""),
  );
  const [tab, setTab] = useState(() => {
    const stored = readStored("reminisce.tab", "graph");
    return roleOf(stored) ? stored : "graph";
  });
  const role = roleOf(tab);
  // After sign in/out or a new family: reload both. A family id opens that family; '' (sign
  // out) drops the current one, so a private family is not left selected.
  const { reload: reloadMe } = me;
  const { reload: reloadFamilies } = families;
  const accountChanged = useCallback(
    (newFamilyId) => {
      reloadMe();
      reloadFamilies();
      if (newFamilyId !== undefined) setFamilyId(newFamilyId);
    },
    [reloadMe, reloadFamilies],
  );
  // A session started from Schedule ("Start now"), handed to the Session view once.
  const [handoff, setHandoff] = useState(null);
  const takeHandoff = useCallback(() => setHandoff(null), [setHandoff]);

  // Default to the first family once the list arrives (or if the stored one is gone).
  const ids = families.data?.map((f) => f.id) || [];
  const activeFamily = ids.includes(familyId) ? familyId : ids[0] || "";

  useEffect(() => {
    try {
      if (activeFamily) localStorage.setItem("reminisce.family", activeFamily);
      localStorage.setItem("reminisce.tab", tab);
    } catch {
      /* storage unavailable: preferences just are not remembered */
    }
  }, [activeFamily, tab]);

  return (
    <ToastProvider>
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <div className="shell">
        <header className="shell__bar">
          <div className="brand">
            <Icon name="sprig" size={32} className="brand__mark" />
            <h1 className="brand__name">Reminisce</h1>
          </div>
          <FamilySwitcher
            families={families}
            activeFamily={activeFamily}
            onChange={setFamilyId}
          />
          <AccountMenu
            me={me}
            activeFamily={activeFamily}
            onChange={accountChanged}
          />
          <SegmentedControl
            className="role-switch"
            legend="View"
            hideLegend
            name="role"
            options={ROLES.map((r) => ({ value: r.id, label: r.label }))}
            value={role.id}
            onChange={(id) => setTab(ROLES.find((r) => r.id === id).home)}
          />
          <nav className="nav" aria-label={`${role.label} sections`}>
            <ul>
              {role.tabs.map((id) => (
                <li key={id}>
                  <button
                    type="button"
                    className="nav__item"
                    aria-current={tab === id ? "page" : undefined}
                    onClick={() => setTab(id)}
                  >
                    <Icon name={TABS[id].icon} />
                    <span>{TABS[id].label}</span>
                  </button>
                </li>
              ))}
            </ul>
          </nav>
        </header>

        <main id="main" className="shell__main" tabIndex={-1}>
          {!activeFamily && (
            <Async
              result={families}
              loadingLabel="Loading families…"
              emptyTitle="No families yet"
              emptyIcon="family"
              empty="Run make run to load the synthetic families."
            >
              {() => null}
            </Async>
          )}
          {activeFamily && (
            <div key={`${activeFamily}-${tab}`} className="view">
              {tab === "upload" && (
                <UploadTab
                  familyId={activeFamily}
                  onViewGraph={() => {
                    families.reload(); // refresh the memory count in the header
                    setTab("graph");
                  }}
                />
              )}
              {tab === "review" && <ReviewTab familyId={activeFamily} />}
              {tab === "graph" && <GraphTab familyId={activeFamily} />}
              {tab === "ask" && <AskTab familyId={activeFamily} />}
              {tab === "search" && <SearchTab familyId={activeFamily} />}
              {tab === "session" && (
                <SessionTab
                  familyId={activeFamily}
                  initialSession={handoff}
                  onSessionTaken={takeHandoff}
                />
              )}
              {tab === "progress" && <ProgressTab familyId={activeFamily} />}
              {tab === "schedule" && (
                <ScheduleTab
                  familyId={activeFamily}
                  onStartSession={(session) => {
                    setHandoff(session);
                    setTab("session");
                  }}
                />
              )}
            </div>
          )}
          <Footer />
        </main>
      </div>
    </ToastProvider>
  );
}
