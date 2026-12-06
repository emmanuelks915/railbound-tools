import { useState, useEffect } from "react";
import { RefreshCw, Hammer, ExternalLink, CheckCircle, XCircle, Lock } from "lucide-react";

// ── types ────────────────────────────────────────────────────────────────────

interface Component {
  key: string;
  display_name: string;
  needed: number;
  owned: number;
  met: boolean;
}

interface Requirement {
  key: string;
  value: string;
}

interface Blueprint {
  assignment_id: string;
  blueprint_id: string;
  name: string;
  image_url: string;
  item_link: string;
  item_id: string;
  quantity_produced: number;
  description: string;
  requirements: Requirement[];
  components: Component[];
  all_components_met: boolean;
  craft_limit: number;
  crafted_times: number;
  uses_remaining: number | null;
  at_limit: boolean;
  assigned_via: string;
}

// ── props ────────────────────────────────────────────────────────────────────

interface CraftingDashboardProps {
  discordId: string;
  selectedCharacterId: string;
  setSelectedCharacterId: (id: string) => void;
  apiFetch: (path: string, options?: RequestInit, discordId?: string) => Promise<any>;
  CharacterSelect: React.ComponentType<{
    discordId: string;
    selectedCharacterId: string;
    setSelectedCharacterId: (id: string) => void;
  }>;
  RequireDiscord: React.ComponentType<{ discordId: string; children: React.ReactNode }>;
}

// ── component ─────────────────────────────────────────────────────────────────

export default function CraftingDashboard({
  discordId,
  selectedCharacterId,
  setSelectedCharacterId,
  apiFetch,
  CharacterSelect,
  RequireDiscord,
}: CraftingDashboardProps) {
  const [blueprints, setBlueprints] = useState<Blueprint[]>([]);
  const [characterName, setCharacterName] = useState("");
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(false);
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});
  const [filterReady, setFilterReady] = useState(false);

  async function load() {
    if (!selectedCharacterId) {
      setBlueprints([]);
      setCharacterName("");
      return;
    }
    setLoading(true);
    setMessage("");
    try {
      const data = await apiFetch(
        `/api/crafting/blueprints?character_id=${selectedCharacterId}`,
        {},
        discordId
      );
      setBlueprints(data.blueprints || []);
      setCharacterName(data.character_name || "");
    } catch (err: any) {
      setMessage(err.message || "Failed to load blueprints.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (discordId) {
      load().catch((err) => setMessage(err.message));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [discordId, selectedCharacterId]);

  function toggleExpanded(id: string) {
    setExpandedIds((prev) => ({ ...prev, [id]: !prev[id] }));
  }

  const visible = filterReady
    ? blueprints.filter((bp) => bp.all_components_met && !bp.at_limit)
    : blueprints;

  const readyCount = blueprints.filter((bp) => bp.all_components_met && !bp.at_limit).length;
  const atLimitCount = blueprints.filter((bp) => bp.at_limit).length;

  return (
    <RequireDiscord discordId={discordId}>
      <section className="card crafting-dashboard-card">
        {/* ── header ── */}
        <div className="card-title-row">
          <div>
            <h2>Crafting</h2>
            <p className="muted-text">
              Browse your blueprints and see what you can craft right now.
            </p>
          </div>
          <button className="ghost" onClick={load} disabled={loading}>
            <RefreshCw size={16} /> Refresh
          </button>
        </div>

        {/* ── character select ── */}
        <CharacterSelect
          discordId={discordId}
          selectedCharacterId={selectedCharacterId}
          setSelectedCharacterId={setSelectedCharacterId}
        />

        {/* ── summary strip ── */}
        {blueprints.length > 0 && (
          <div className="summary">
            <div>
              <span>Blueprints</span>
              <strong>{blueprints.length}</strong>
            </div>
            <div>
              <span>Ready to craft</span>
              <strong className={readyCount > 0 ? "good" : ""}>{readyCount}</strong>
            </div>
            <div>
              <span>At limit</span>
              <strong className={atLimitCount > 0 ? "bad" : ""}>{atLimitCount}</strong>
            </div>
          </div>
        )}

        {message && <p className="message">{message}</p>}

        {/* ── filter toolbar ── */}
        {blueprints.length > 0 && (
          <div className="skill-toolbar">
            <label style={{ flexDirection: "row", alignItems: "center", gap: "8px" }}>
              <input
                type="checkbox"
                checked={filterReady}
                onChange={(e) => setFilterReady(e.target.checked)}
              />
              Show craftable only
            </label>
            <span className="muted-text" style={{ fontSize: "0.82rem" }}>
              {visible.length} of {blueprints.length} blueprints
            </span>
          </div>
        )}

        {/* ── empty states ── */}
        {!selectedCharacterId && (
          <p className="muted-text" style={{ marginTop: "16px" }}>
            Select an OC to see their blueprints.
          </p>
        )}
        {selectedCharacterId && !loading && blueprints.length === 0 && (
          <p className="muted-text" style={{ marginTop: "16px" }}>
            {characterName || "This character"} has no blueprints assigned yet.
          </p>
        )}

        {/* ── blueprint cards ── */}
        <div className="item-list" style={{ marginTop: "16px" }}>
          {visible.map((bp) => {
            const expanded = !!expandedIds[bp.assignment_id];
            const statusLabel = bp.at_limit
              ? "At Limit"
              : bp.all_components_met
              ? "Ready"
              : "Missing Resources";
            const statusClass = bp.at_limit ? "bad" : bp.all_components_met ? "good" : "";

            return (
              <div
                key={bp.assignment_id}
                className={`item-card blueprint-card ${bp.at_limit ? "at-limit" : ""}`}
              >
                {/* ── card header ── */}
                <div className="card-title-row">
                  <div style={{ display: "flex", gap: "12px", alignItems: "flex-start" }}>
                    {bp.image_url && (
                      <img
                        src={bp.image_url}
                        alt={bp.name}
                        style={{
                          width: "48px",
                          height: "48px",
                          objectFit: "cover",
                          borderRadius: "6px",
                          border: "1px solid #2a1f10",
                          flexShrink: 0,
                        }}
                        onError={(e) => {
                          (e.target as HTMLImageElement).style.display = "none";
                        }}
                      />
                    )}
                    <div>
                      <h3 style={{ display: "flex", alignItems: "center", gap: "8px" }}>
                        {bp.name}
                        {bp.item_link && (
                          <a
                            href={bp.item_link}
                            target="_blank"
                            rel="noopener noreferrer"
                            style={{ color: "#c8922a", lineHeight: 1 }}
                            title="View item sheet"
                          >
                            <ExternalLink size={13} />
                          </a>
                        )}
                      </h3>
                      <p style={{ fontSize: "0.82rem", color: "#9a8060" }}>
                        Produces ×{bp.quantity_produced}
                        {bp.craft_limit > 0
                          ? ` · ${bp.crafted_times}/${bp.craft_limit} uses`
                          : " · Unlimited uses"}
                        {bp.assigned_via !== "staff" && ` · Via ${bp.assigned_via}`}
                      </p>
                    </div>
                  </div>
                  <span className={`pill ${statusClass}`}>{statusLabel}</span>
                </div>

                {/* ── description ── */}
                {bp.description && (
                  <p style={{ fontSize: "0.88rem", color: "#c8b89a", margin: "8px 0" }}>
                    {bp.description}
                  </p>
                )}

                {/* ── component checklist ── */}
                {bp.components.length > 0 && (
                  <div className="crafting-components">
                    <p
                      style={{
                        fontSize: "0.78rem",
                        textTransform: "uppercase",
                        letterSpacing: "0.06em",
                        color: "#6a5030",
                        marginBottom: "8px",
                        fontWeight: 600,
                      }}
                    >
                      Components
                    </p>
                    <div style={{ display: "flex", flexDirection: "column", gap: "5px" }}>
                      {bp.components.map((comp) => (
                        <div
                          key={comp.key}
                          style={{
                            display: "flex",
                            justifyContent: "space-between",
                            alignItems: "center",
                            padding: "5px 10px",
                            background: comp.met ? "#0d1a0d" : "#1a0d0d",
                            borderRadius: "5px",
                            border: `1px solid ${comp.met ? "#1e3a1e" : "#3a1e1e"}`,
                            fontSize: "0.86rem",
                          }}
                        >
                          <span style={{ display: "flex", alignItems: "center", gap: "7px" }}>
                            {comp.met ? (
                              <CheckCircle size={13} style={{ color: "#6abf80", flexShrink: 0 }} />
                            ) : (
                              <XCircle size={13} style={{ color: "#bf6a6a", flexShrink: 0 }} />
                            )}
                            {comp.display_name !== comp.key
                              ? comp.display_name
                              : comp.key}
                          </span>
                          <span
                            style={{
                              color: comp.met ? "#6abf80" : "#bf6a6a",
                              fontWeight: 600,
                              fontSize: "0.82rem",
                            }}
                          >
                            {comp.owned}/{comp.needed}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* ── expanded details ── */}
                {expanded && (
                  <div className="skill-details" style={{ marginTop: "12px" }}>
                    {bp.requirements.length > 0 && (
                      <div>
                        <p
                          style={{
                            fontSize: "0.78rem",
                            textTransform: "uppercase",
                            letterSpacing: "0.06em",
                            color: "#6a5030",
                            fontWeight: 600,
                            marginBottom: "6px",
                          }}
                        >
                          Requirements
                        </p>
                        <div style={{ display: "flex", flexWrap: "wrap", gap: "6px" }}>
                          {bp.requirements.map((req) => (
                            <span
                              key={req.key}
                              style={{
                                background: "#1e160a",
                                border: "1px solid #2a1f10",
                                borderRadius: "4px",
                                padding: "3px 8px",
                                fontSize: "0.8rem",
                                color: "#c8b89a",
                              }}
                            >
                              {req.key}: {req.value}
                            </span>
                          ))}
                        </div>
                      </div>
                    )}
                    {bp.uses_remaining !== null && (
                      <p style={{ fontSize: "0.86rem", marginTop: "8px" }}>
                        <strong>Uses remaining:</strong> {bp.uses_remaining}
                      </p>
                    )}
                  </div>
                )}

                {/* ── actions ── */}
                <div className="actions" style={{ marginTop: "12px" }}>
                  <button className="ghost" onClick={() => toggleExpanded(bp.assignment_id)}>
                    {expanded ? "Hide Details" : "Details"}
                  </button>

                  {bp.at_limit ? (
                    <button disabled>
                      <Lock size={15} /> Limit Reached
                    </button>
                  ) : bp.all_components_met ? (
                    <button
                      className="craft-btn"
                      onClick={() => {
                        // Phase 1: guide player to Discord to craft
                        // Phase 2: wire to Keystone API
                        window.open(
                          `https://discord.com/channels/${import.meta.env.VITE_GUILD_ID || ""}`,
                          "_blank"
                        );
                      }}
                    >
                      <Hammer size={15} /> Craft in Discord
                    </button>
                  ) : (
                    <button disabled>
                      <XCircle size={15} /> Missing Resources
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>

        {/* ── at-limit blueprints note ── */}
        {atLimitCount > 0 && !filterReady && (
          <p
            className="muted-text"
            style={{ marginTop: "16px", fontSize: "0.84rem", textAlign: "center" }}
          >
            {atLimitCount} blueprint{atLimitCount > 1 ? "s" : ""} at craft limit — contact staff
            to have them refreshed or removed.
          </p>
        )}
      </section>
    </RequireDiscord>
  );
}
