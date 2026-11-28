-- Explicit laboratory configuration. Never enable persistent writes implicitly.
return {
    project="light-in-the-abyss",
    worldVersion="lab-v1",
    persistenceMode="session-only",
    dataStoreName="LightInTheAbyss_Player_v2",
    leaseSeconds=120,
    autosaveSeconds=35,
    defaultLayer="lab",
    defaultAnchor="lab-start",
    migrations={}, -- explicit version -> oldLayer:oldAnchor -> {layerId,anchorId}
    activation={
        bounds={-128,-128,-128,128,128,128}, -- laboratory, NOT world envelope
        regionStuds=64,budget=64,nearRadius=1,fallSamples=8,
        gravity=196.2,lookaheadSeconds=1.5,graceSeconds=5,
    },
    anchors={{id="lab-start",layerId="lab",enabled=true,modelName="StartArea",partName="Spawn"}},
}
