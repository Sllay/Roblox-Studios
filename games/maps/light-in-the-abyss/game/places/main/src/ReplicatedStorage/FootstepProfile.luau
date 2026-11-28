-- Semantic cues only. Add IDs exclusively after rights and target access review.
return table.freeze({
    defaultCue="step-stone",
    materialCues=table.freeze({
        Grass="step-grass",LeafyGrass="step-grass",Ground="step-earth",Mud="step-mud",
        Sand="step-sand",Snow="step-snow",Ice="step-ice",Wood="step-wood",WoodPlanks="step-wood",
        Rock="step-stone",Slate="step-stone",Basalt="step-stone",Limestone="step-stone",
        Concrete="step-stone",Cobblestone="step-stone",Metal="step-metal",DiamondPlate="step-metal",
        CorrodedMetal="step-metal",Water="step-water",
    }),
    approvedAssets=table.freeze({}), -- no fabricated audio IDs
})
