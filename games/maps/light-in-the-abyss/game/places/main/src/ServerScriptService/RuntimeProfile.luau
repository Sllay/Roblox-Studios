-- T1 world candidate; laboratory spawn and session-only saves remain explicit.
local W=require(game:GetService("ReplicatedStorage"):WaitForChild("Game"):WaitForChild("WorldManifest"))
return {
    project="light-in-the-abyss",
    worldVersion=W.worldVersion,
    persistenceMode="session-only",
    dataStoreName="LightInTheAbyss_Player_v2",
    leaseSeconds=120,
    autosaveSeconds=35,
    defaultLayer=W.layers[1].id,
    defaultAnchor="lab-start",
    migrations={["lab-v1"]={["lab:lab-start"]={layerId=W.layers[1].id,anchorId="lab-start"}}},
    persistentTarget=nil, -- explicit reviewed target required before enabling DataStore
    curseRelief={}, -- no fabricated safe zone geometry
    activation={
        bounds=W.bounds, -- provisional logical envelope, NOT engine-certified
        regionStuds=W.regionStuds,budget=64,nearRadius=1,fallSamples=8,
        gravity=196.2,lookaheadSeconds=1.5,graceSeconds=5,
    },
    anchors={{id="lab-start",layerId=W.layers[1].id,enabled=true,modelName="StartArea",partName="Spawn"}},
}
