import React, { useEffect, useMemo, useState } from "react";

type ReviewFinding = {
  title: string;
  severity: "low" | "medium" | "high" | "critical";
  summary: string;
  file_path?: string;
  line?: number | null;
};

type ReviewResult = {
  decision: "approved" | "changes_requested" | "blocked";
  findings: ReviewFinding[];
  missing_tests: string[];
  blocking_issues: string[];
  action_items: string[];
  final_summary: string;
};

type ValidationResult = {
  status: "passed" | "failed" | "skipped";
  commands: string[];
  output: string;
};

type RunRecord = {
  id: string;
  objective: string;
  repo_url: string;
  state: string;
  base_branch: string;
  target_branch: string;
  provider_profile: string;
  open_pr: boolean;
  branch_name: string;
  pr_url: string;
  pr_number?: number | null;
  summary: string;
  diff_text: string;
  changed_files: string[];
  review?: ReviewResult | null;
  validation?: ValidationResult | null;
  error: string;
  created_at: string;
  updated_at: string;
};

type RunEvent = {
  id: string;
  kind: string;
  message: string;
  payload: Record<string, unknown>;
  created_at: string;
};

type ModelProfile = {
  name: string;
  base_url: string;
  model_name: string;
  api_key: string;
  temperature: number;
  max_tokens: number;
};

type SettingsPayload = {
  github: { configured: boolean };
  models: {
    coding_profiles: ModelProfile[];
    review_profile?: ModelProfile | null;
  };
};

const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

const initialRunForm = {
  objective: "",
  repo_url: "",
  base_branch: "main",
  target_branch: "",
  provider_profile: "qwen-local",
  open_pr: true,
};

const initialProfiles: SettingsPayload["models"] = {
  coding_profiles: [
    {
      name: "qwen-local",
      base_url: "http://localhost:11434/v1",
      model_name: "qwen2.5-coder:latest",
      api_key: "",
      temperature: 0.1,
      max_tokens: 3200,
    },
    {
      name: "kimi-remote",
      base_url: "https://api.moonshot.ai/v1",
      model_name: "kimi-k2",
      api_key: "",
      temperature: 0.1,
      max_tokens: 3200,
    },
  ],
  review_profile: {
    name: "review-default",
    base_url: "http://localhost:11434/v1",
    model_name: "qwen2.5-coder:latest",
    api_key: "",
    temperature: 0.1,
    max_tokens: 3200,
  },
};

const tabs = ["New Run", "Run Timeline", "Diff & Files", "Review Findings", "Settings"] as const;
type Tab = (typeof tabs)[number];

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
    },
    ...init,
  });
  if (!response.ok) {
    const body = await response.text();
    throw new Error(body || `Request failed: ${response.status}`);
  }
  return response.json() as Promise<T>;
}

export function App() {
  const [activeTab, setActiveTab] = useState<Tab>("New Run");
  const [runs, setRuns] = useState<RunRecord[]>([]);
  const [selectedRunId, setSelectedRunId] = useState<string>("");
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [settings, setSettings] = useState<SettingsPayload>({
    github: { configured: false },
    models: initialProfiles,
  });
  const [runForm, setRunForm] = useState(initialRunForm);
  const [githubToken, setGithubToken] = useState("");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");

  const selectedRun = useMemo(
    () => runs.find((item) => item.id === selectedRunId) || runs[0] || null,
    [runs, selectedRunId],
  );

  useEffect(() => {
    void refreshRuns();
    void refreshSettings();
  }, []);

  useEffect(() => {
    if (!selectedRun) {
      return;
    }
    void refreshEvents(selectedRun.id);
  }, [selectedRun?.id]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      void refreshRuns();
      if (selectedRun?.id) {
        void refreshEvents(selectedRun.id);
      }
    }, 4000);
    return () => window.clearInterval(timer);
  }, [selectedRun?.id]);

  async function refreshRuns() {
    const nextRuns = await fetchJson<RunRecord[]>("/api/runs");
    setRuns(nextRuns);
    if (!selectedRunId && nextRuns[0]) {
      setSelectedRunId(nextRuns[0].id);
    }
  }

  async function refreshEvents(runId: string) {
    const nextEvents = await fetchJson<RunEvent[]>(`/api/runs/${runId}/events`);
    setEvents(nextEvents);
  }

  async function refreshSettings() {
    const nextSettings = await fetchJson<SettingsPayload>("/api/settings");
    setSettings(nextSettings);
    if (nextSettings.models.coding_profiles[0]) {
      setRunForm((current) => ({
        ...current,
        provider_profile: nextSettings.models.coding_profiles[0].name,
      }));
    }
  }

  async function submitRun(event: React.FormEvent) {
    event.preventDefault();
    setSaving(true);
    setMessage("");
    try {
      const created = await fetchJson<RunRecord>("/api/runs", {
        method: "POST",
        body: JSON.stringify(runForm),
      });
      setRunForm(initialRunForm);
      setSelectedRunId(created.id);
      setActiveTab("Run Timeline");
      setMessage("Run queued.");
      await refreshRuns();
    } catch (error) {
      setMessage(String(error));
    } finally {
      setSaving(false);
    }
  }

  async function saveGithub(event: React.FormEvent) {
    event.preventDefault();
    setSaving(true);
    setMessage("");
    try {
      const next = await fetchJson<SettingsPayload>("/api/settings/github", {
        method: "POST",
        body: JSON.stringify({ token: githubToken }),
      });
      setSettings(next);
      setGithubToken("");
      setMessage("GitHub settings saved.");
    } catch (error) {
      setMessage(String(error));
    } finally {
      setSaving(false);
    }
  }

  async function saveModels(event: React.FormEvent) {
    event.preventDefault();
    setSaving(true);
    setMessage("");
    try {
      const next = await fetchJson<SettingsPayload>("/api/settings/models", {
        method: "POST",
        body: JSON.stringify(settings.models),
      });
      setSettings(next);
      setMessage("Model settings saved.");
    } catch (error) {
      setMessage(String(error));
    } finally {
      setSaving(false);
    }
  }

  async function postRunAction(path: string) {
    if (!selectedRun) {
      return;
    }
    setSaving(true);
    setMessage("");
    try {
      await fetchJson(`/api/runs/${selectedRun.id}/${path}`, {
        method: "POST",
      });
      setMessage(`Run ${path} request sent.`);
      await refreshRuns();
      await refreshEvents(selectedRun.id);
    } catch (error) {
      setMessage(String(error));
    } finally {
      setSaving(false);
    }
  }

  function updateProfile(index: number, field: keyof ModelProfile, value: string | number) {
    setSettings((current) => {
      const codingProfiles = current.models.coding_profiles.map((profile, profileIndex) =>
        profileIndex === index ? { ...profile, [field]: value } : profile,
      );
      return {
        ...current,
        models: {
          ...current.models,
          coding_profiles: codingProfiles,
        },
      };
    });
  }

  function updateReviewProfile(field: keyof ModelProfile, value: string | number) {
    setSettings((current) => ({
      ...current,
      models: {
        ...current.models,
        review_profile: {
          ...(current.models.review_profile || initialProfiles.review_profile!),
          [field]: value,
        },
      },
    }));
  }

  return (
    <main className="shell">
      <aside className="sidebar">
        <div className="brand">
          <span className="pill">Single-user shipping console</span>
          <h1>PatchPilot</h1>
          <p>Prompt, branch, diff, review, and PR in one operator view.</p>
        </div>

        <nav className="tabrail">
          {tabs.map((tab) => (
            <button
              key={tab}
              className={tab === activeTab ? "tab active" : "tab"}
              onClick={() => setActiveTab(tab)}
              type="button"
            >
              {tab}
            </button>
          ))}
        </nav>

        <section className="runrail">
          <div className="sectionhead">
            <h2>Recent Runs</h2>
            <button type="button" onClick={() => void refreshRuns()}>
              Refresh
            </button>
          </div>
          {runs.length === 0 ? (
            <p className="muted">No runs yet.</p>
          ) : (
            runs.map((run) => (
              <button
                key={run.id}
                type="button"
                className={selectedRun?.id === run.id ? "runitem active" : "runitem"}
                onClick={() => setSelectedRunId(run.id)}
              >
                <span className={`state state-${run.state}`}>{run.state}</span>
                <strong>{run.objective}</strong>
                <small>{run.repo_url}</small>
              </button>
            ))
          )}
        </section>
      </aside>

      <section className="workspace">
        <header className="hero">
          <div>
            <p className="eyebrow">Always-on reviewer loop</p>
            <h2>
              {selectedRun ? selectedRun.objective : "Create a run to begin shipping from a prompt."}
            </h2>
            <p className="lead">
              {selectedRun
                ? `Branch ${selectedRun.branch_name || "pending"} • Provider ${selectedRun.provider_profile}`
                : "Connect GitHub, point to a repository, choose a coding profile, and queue a run."}
            </p>
          </div>
          <div className="heroactions">
            <button type="button" disabled={!selectedRun || saving} onClick={() => void postRunAction("retry")}>
              Retry Run
            </button>
            <button type="button" disabled={!selectedRun || saving} onClick={() => void postRunAction("cancel")}>
              Cancel Run
            </button>
          </div>
        </header>

        {message ? <div className="notice">{message}</div> : null}

        {activeTab === "New Run" ? (
          <section className="panel">
            <h3>New Run</h3>
            <form className="formgrid" onSubmit={submitRun}>
              <label className="field field-wide">
                <span>Objective</span>
                <textarea
                  value={runForm.objective}
                  onChange={(event) => setRunForm({ ...runForm, objective: event.target.value })}
                  placeholder="Add a dashboard state summary and cover it with tests."
                  rows={5}
                />
              </label>
              <label className="field field-wide">
                <span>Repository URL</span>
                <input
                  value={runForm.repo_url}
                  onChange={(event) => setRunForm({ ...runForm, repo_url: event.target.value })}
                  placeholder="https://github.com/owner/repo.git"
                />
              </label>
              <label className="field">
                <span>Base Branch</span>
                <input
                  value={runForm.base_branch}
                  onChange={(event) => setRunForm({ ...runForm, base_branch: event.target.value })}
                />
              </label>
              <label className="field">
                <span>Target Branch</span>
                <input
                  value={runForm.target_branch}
                  onChange={(event) => setRunForm({ ...runForm, target_branch: event.target.value })}
                  placeholder="patchpilot/..."
                />
              </label>
              <label className="field">
                <span>Coding Profile</span>
                <select
                  value={runForm.provider_profile}
                  onChange={(event) => setRunForm({ ...runForm, provider_profile: event.target.value })}
                >
                  {settings.models.coding_profiles.map((profile) => (
                    <option key={profile.name} value={profile.name}>
                      {profile.name}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field checkbox">
                <input
                  checked={runForm.open_pr}
                  onChange={(event) => setRunForm({ ...runForm, open_pr: event.target.checked })}
                  type="checkbox"
                />
                <span>Open pull request when review passes</span>
              </label>
              <button className="cta" disabled={saving} type="submit">
                Queue Run
              </button>
            </form>
          </section>
        ) : null}

        {activeTab === "Run Timeline" ? (
          <section className="panel">
            <h3>Run Timeline</h3>
            {selectedRun ? (
              <div className="timeline">
                <div className="summarygrid">
                  <article>
                    <span className="metric">State</span>
                    <strong>{selectedRun.state}</strong>
                  </article>
                  <article>
                    <span className="metric">Validation</span>
                    <strong>{selectedRun.validation?.status || "pending"}</strong>
                  </article>
                  <article>
                    <span className="metric">Review</span>
                    <strong>{selectedRun.review?.decision || "pending"}</strong>
                  </article>
                  <article>
                    <span className="metric">Pull Request</span>
                    <strong>{selectedRun.pr_url ? "opened" : "not published"}</strong>
                  </article>
                </div>
                {events.map((event) => (
                  <article key={event.id} className="eventcard">
                    <div className="eventmeta">
                      <span>{event.kind}</span>
                      <time>{new Date(event.created_at).toLocaleString()}</time>
                    </div>
                    <p>{event.message}</p>
                  </article>
                ))}
              </div>
            ) : (
              <p className="muted">Select a run to inspect its timeline.</p>
            )}
          </section>
        ) : null}

        {activeTab === "Diff & Files" ? (
          <section className="panel">
            <h3>Diff & Files</h3>
            {selectedRun ? (
              <>
                <div className="chips">
                  {selectedRun.changed_files.length > 0 ? (
                    selectedRun.changed_files.map((file) => <span key={file}>{file}</span>)
                  ) : (
                    <span>No files changed yet.</span>
                  )}
                </div>
                <pre className="codeblock">{selectedRun.diff_text || "Diff will appear after implementation."}</pre>
              </>
            ) : (
              <p className="muted">Select a run to inspect the diff.</p>
            )}
          </section>
        ) : null}

        {activeTab === "Review Findings" ? (
          <section className="panel">
            <h3>Review Findings</h3>
            {selectedRun?.review ? (
              <>
                <div className={`decision decision-${selectedRun.review.decision}`}>
                  {selectedRun.review.decision}
                </div>
                <p className="lead">{selectedRun.review.final_summary}</p>
                <div className="findinglist">
                  {selectedRun.review.findings.map((finding) => (
                    <article key={`${finding.title}-${finding.file_path}`} className="findingcard">
                      <div className="eventmeta">
                        <span className={`severity severity-${finding.severity}`}>{finding.severity}</span>
                        <strong>{finding.title}</strong>
                      </div>
                      <p>{finding.summary}</p>
                      {finding.file_path ? <small>{finding.file_path}</small> : null}
                    </article>
                  ))}
                </div>
                <div className="columns">
                  <article>
                    <h4>Blocking Issues</h4>
                    {selectedRun.review.blocking_issues.map((item) => (
                      <p key={item}>{item}</p>
                    ))}
                  </article>
                  <article>
                    <h4>Missing Tests</h4>
                    {selectedRun.review.missing_tests.map((item) => (
                      <p key={item}>{item}</p>
                    ))}
                  </article>
                  <article>
                    <h4>Action Items</h4>
                    {selectedRun.review.action_items.map((item) => (
                      <p key={item}>{item}</p>
                    ))}
                  </article>
                </div>
              </>
            ) : (
              <p className="muted">Findings will appear after the reviewer finishes.</p>
            )}
          </section>
        ) : null}

        {activeTab === "Settings" ? (
          <section className="panel">
            <h3>Settings</h3>
            <div className="settingsgrid">
              <form className="settingscard" onSubmit={saveGithub}>
                <h4>GitHub</h4>
                <p>Current status: {settings.github.configured ? "configured" : "not configured"}</p>
                <label className="field">
                  <span>Token</span>
                  <input
                    type="password"
                    value={githubToken}
                    onChange={(event) => setGithubToken(event.target.value)}
                    placeholder="ghp_..."
                  />
                </label>
                <button type="submit" disabled={saving}>
                  Save GitHub Token
                </button>
              </form>

              <form className="settingscard settingscard-wide" onSubmit={saveModels}>
                <h4>Model Profiles</h4>
                {settings.models.coding_profiles.map((profile, index) => (
                  <div className="profilegrid" key={profile.name}>
                    <h5>{profile.name}</h5>
                    <label className="field">
                      <span>Base URL</span>
                      <input
                        value={profile.base_url}
                        onChange={(event) => updateProfile(index, "base_url", event.target.value)}
                      />
                    </label>
                    <label className="field">
                      <span>Model Name</span>
                      <input
                        value={profile.model_name}
                        onChange={(event) => updateProfile(index, "model_name", event.target.value)}
                      />
                    </label>
                    <label className="field">
                      <span>API Key</span>
                      <input
                        type="password"
                        value={profile.api_key}
                        onChange={(event) => updateProfile(index, "api_key", event.target.value)}
                      />
                    </label>
                  </div>
                ))}

                {settings.models.review_profile ? (
                  <div className="profilegrid">
                    <h5>Review Profile</h5>
                    <label className="field">
                      <span>Base URL</span>
                      <input
                        value={settings.models.review_profile.base_url}
                        onChange={(event) => updateReviewProfile("base_url", event.target.value)}
                      />
                    </label>
                    <label className="field">
                      <span>Model Name</span>
                      <input
                        value={settings.models.review_profile.model_name}
                        onChange={(event) => updateReviewProfile("model_name", event.target.value)}
                      />
                    </label>
                    <label className="field">
                      <span>API Key</span>
                      <input
                        type="password"
                        value={settings.models.review_profile.api_key}
                        onChange={(event) => updateReviewProfile("api_key", event.target.value)}
                      />
                    </label>
                  </div>
                ) : null}
                <button type="submit" disabled={saving}>
                  Save Model Settings
                </button>
              </form>
            </div>
          </section>
        ) : null}
      </section>
    </main>
  );
}
