-- Candidate environment in the R14 composition vocabulary; no fabricated IDs.
return {
    bands={
        {depth=0,ambientRGB={143,153,165},fogRGB={185,210,226},fogStartStuds=80,fogEndStuds=900,brightness=2.2,audioCues={{cueId="surface-wind",gain=.32}}},
        {depth=128,ambientRGB={110,133,143},fogRGB={139,178,187},fogStartStuds=40,fogEndStuds=540,brightness=1.7,audioCues={{cueId="surface-wind",gain=.15},{cueId="abyss-air",gain=.24}}},
        {depth=512,ambientRGB={77,99,109},fogRGB={83,122,138},fogStartStuds=20,fogEndStuds=300,brightness=1.2,audioCues={{cueId="abyss-air",gain=.34}}},
    },
    approvedAssets={}, -- requires explicit rights + target access
    maxLoops=3,maxOneShots=2,telemetrySeconds=30,
    modeCues={jump="jump",climb="climb-grip",swim="water-entry",ragdoll="impact-heavy"},
    landingCue="landing",curseCue="curse-breath",
}
