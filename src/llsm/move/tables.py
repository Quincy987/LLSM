"""Every kind of object SCIA keeps in a model, sorted by what a move does with it. Deny by default.

SCIA's own object log in the file (``read_report_index().counts``) names every table that holds objects. A move
may only touch a model whose every table is classified here; one object in a table that is not is a refusal, with
the table named. Measured in docs/verify/model-move.md (phase0/geometry/spike.py): what "follows the nodes" was
read back unchanged after the nodes moved, and a calculation gave the same column forces before and after.
"""
from __future__ import annotations

from ..scia import esa_contents as ec

MOVED_BY_LLSM = {
    "EP_DSG_Elements.EP_StructNode.1": "nodes",
    "DataAddLoad.EP_SurfaceForceFree.1": "free surface loads",
}
FOLLOWS_NODES = {
    "EP_DSG_Elements.EP_Beam.1": "members 1D",
    "EP_DSG_Elements.EP_Plane.1": "members 2D (plates)",
    "DataAddSupport.EP_PointSupportPoint.1": "point supports in nodes",
    "DataAddScia.EP_Hinge.1": "hinges on members",
    "DataAddSupport.EP_LineSupportLine.1": "line supports on members",
    "DataAddScia.EP_LineHingeSurface.1": "line hinges on plate edges",
    "DataAddLoad.EP_SurfaceForceSurface.1": "surface loads on plates",
    "DataAddLoad.EP_LineForceSurface.1": "line loads on plate edges",
    # 2026-12-17 (phase0/move_kinds): all 21 of N01 byte-identical by own id after a move (they refer to nodes);
    # on the deck one added, moved and calculated: forces equal to the last digit.
    "EP_DSG_Elements.EP_SlabInternalEdge.1": "internal edges of plates",
    # 2026-12-17: identical by own id after a move on N01 (39, 96, 1) and on the calculated deck (4, 4, 1; SCIA's
    # calculation makes them), whose forces after a calculation of the moved model are equal to the last digit.
    "EP_DSG_Elements.EP_Intersect.1": "intersections of 2D members",
    "DataAddScia.8.00.BoundaryOnSlab.1": "boundaries on plates",
    "Prestressing.EP_TendonTableIdsESA_EPW.1": "a prestressing tendon table",
}
BUCKLING = ec.BUCKLING_DATA
# Kinds accepted on record-by-record measurements: the plan reads every record (records.all_records, counted against
# SCIA's object log) and the read-back compares them by own id (buckling data only when the write kept them).
CHECKED_BY_RECORD = ("EP_DSG_Elements.EP_SlabInternalEdge.1", "EP_DSG_Elements.EP_Intersect.1",
                     "DataAddScia.8.00.BoundaryOnSlab.1", "Prestressing.EP_TendonTableIdsESA_EPW.1", BUCKLING)
# Recomputed by SCIA's calculation: kept by the move, but they describe the model before it.
REGENERATED = {
    "EP_Model.EP_FEM_Model.1": "the FE mesh",
    "EP_Model.EP_SolverInfo.1": "the solver's record",
    # 2026-12-17: writing the nodes removes them all (N01 168 and 51, the deck 138 and 5); SCIA's next calculation
    # makes them again (N01: 168 and 51), and the deck calculated after a move gives the same forces.
    "DataAddLoad.8.00.EP_GeneratedForceSur.1": "loads SCIA generates from free loads",
    "DataAddSupport.EP_3DMeshData.1": "3D mesh data",
    # 2026-12-17 (phase0/buckling): one record per member, pointed at by the member, holding only the member's length
    # in parts from 0 to its end, the section's two moments of inertia, the material's E and the member's own id
    # (every byte of N01's 28, the kademuur's 32 and the deck's 4 accounted for). A calculation of the untouched model
    # rewrites them with the same content; writing N01's nodes removed all 28 and its next calculation made them again
    # equal to the original per member; on the kademuur and the deck the write kept them unchanged, and a calculation
    # kept the same content.
    BUCKLING: "buckling data of members",
}
# Of those, the ones the write may remove: the read-back accepts their count 0 and says so; kept, a kind that is also
# CHECKED_BY_RECORD must be unchanged record for record.
REMOVED_BY_THE_WRITE = ("DataAddLoad.8.00.EP_GeneratedForceSur.1", "DataAddSupport.EP_3DMeshData.1", BUCKLING)
REGENERATED_FAMILIES = ("EP_Results.", "BasicResults.", "TableResults.")
# Definitions, settings, libraries, documents and drawing styles: no place in the model.
NO_PLACE = {
    "DataSetScia.EP_LoadCase.1", "DataSetScia.EP_LoadGroup.1", "DataSetSciaTom.EP_LoadCombi.1",
    "DataSetSciaTom.EP_NonlinearCombi.1", "DataSetSciaTom.EP_SelectedLC.1", "DataSetSciaTom.Combi_LcCoeff.1",
    "DataSetSciaTra.EP_DumperSetupData.1",
    "EP_CrossSection.EP_CssGener.1", "EP_Material.EP_Material.1",
    "EP_DSG_Elements.EP_DataLayer.1", "EP_DSG_Elements.8.00.EP_DataLayerActi.1",
    "DataLibScia.EP_NonLinearFunction.1", "DataLibScia.EP_Subsoil.1", "DataLibScia.EP_WindSpeedAtCity.1",
    "DataLibScia.10.00.EP_BasicReinf.1", "DataLibScia.10.00.EP_DesignGroup.1", "DataLibScia.10.00.EP_SetupsDsStorage.1",
    "DataLibScia.14.00.EP_Fibres.1", "DataLibScia.8.00.SetupAdaptor.1", "DataLibScia.SetupManager.1",
    "DataLibSciaCads.EP_ShearConnectors.1", "Prestressing.TypeOfStressing.1",
    "EP_CodeManager.EP_CodeManager.1", "EP_DsUnit.Units.1",
    "EP_Model.10.00.EP_DeveSetup.1", "EP_Model.10.00.EP_MeshSetup.1", "EP_Model.10.00.EP_SolverSetup.1",
    "EP_GraphicDsObjects.EP_BaseDataProjectHeader.1", "EP_GraphicDsObjects.EP_DsSceneSetup.1",
    "EP_DrawSupport.EP_DsSceneDrawContainer.1", "ScaleAdministrator.EP_DsScaleSetup.1",
    "EP_DSG_Elements.EP_DimensionStyleManager.1", "EP_DSG_Elements.EP_DrawingRule.1", "EP_DSG_Elements.EP_Hatching.1",
    "EP_DSG_Elements.EP_LabelTypeManager.1", "EP_DSG_Elements.EP_AGSetupData.1", "EP_DSG_Elements.EP_CSESetupData.1",
    "EP_DSG_Elements.8.00.VFZoneDlgEditor.1",
    # A display filter per plate (one per 2D member in both models measured), and slab drawing attributes.
    "EP_DSG_Elements.14.00.EP_DsContainerE2DMFilter_Plane.1", "DataAddConcrete.10.00.ConcreteSlabDrawAttribute.1",
    "EP_DsDb.8.00.XEP_DsDbLib_DataStorage.1", "EP_IO_IFC.8.00.EP_IfcProject.1", "EP_Windows.EP_ViewEnvelopeLayoutData.1",
    "EP_PicturesGalery.EP_DsPictureGalery.1",
}
NO_PLACE_FAMILIES = ("CodeECNew.", "CodeNEN.", "EP_CodeBaseConcrete.", "EP_CodeBaseSteel.", "ReinforcementManager.",
                     "EP_MaterialEC.", "EP_MaterialNEN.", "CrossSection.", "XEP_DocumentData.", "EP_DsDocument.",
                     "DocumentPicture.", "DsAddData.", "DsEnvironment.")
# The user coordinate system is a drawing aid: it stays where it is (no load is given in it: a free load's system is
# GCS, member LCS or load LCS).
NOT_MOVED = {"EP_DSG_Elements.EP_DataUCS.1": "the user coordinate system (UCS), a drawing aid: it stays where it is"}

# Kinds a move refuses, by what they are and, where measured (2026-12-17, docs/verify/model-move.md), why.
_UNPROVEN = "unchanged by a move, not proven by a calculation"
KNOWN_BUT_NOT_HANDLED = {
    "EP_DSG_Elements.EP_RedistStrip.1": "averaging strips: they keep their old place (they hold coordinates)",
    "DataAddScia.EP_SectionOnSlab.1": "sections on plates: they keep their old place (they hold coordinates)",
    "DataAddScia.EP_PointMeshPoint.1": f"mesh points: {_UNPROVEN}",
    "EP_DSG_Elements.8.00.EP_StoreyActivityGroup.1": f"storeys: {_UNPROVEN}",
    "EP_DSG_Elements.EP_DrawDimensionLine_3D.1": "dimension lines: they keep their old place",
    "EPSelectManager.EP_DBSelectItem.1": f"stored selections: {_UNPROVEN}",
    "EP_GraphicDsObjects.EP_UniversalDataStorage.1": "graphic storage: some records keep old coordinates (4 of 18 on N01)",
    "DataAddLoad.EP_PointForceFree.1": "free point loads",
    "DataAddLoad.EP_LineForceFree.1": "free line loads",
    "DataAddLoad.EP_PointForceLine.1": "point loads on members",
    "DataAddLoad.EP_LineForceLine.1": "line loads on members",
    "DataAddLoad.EP_PointMomentPoint.1": "point moments in nodes",
    "DataAddSupport.EP_LineSupportSurface.1": "line supports on plate edges",
    "EP_DataAddStructure.EP_RigidArm.1": "rigid arms",
    "EP_DSG_Elements.EP_OpenSlab.1": "openings in plates",
}

CLASSES = ("moved by LLSM", "follows the nodes", "regenerated by a calculation", "no place in the model",
           "not moved", "unknown")


def classify(progid: str) -> str:
    if progid in MOVED_BY_LLSM:
        return "moved by LLSM"
    if progid in FOLLOWS_NODES:
        return "follows the nodes"
    if progid in REGENERATED or progid.startswith(REGENERATED_FAMILIES):
        return "regenerated by a calculation"
    if progid in NO_PLACE or progid.startswith(NO_PLACE_FAMILIES):
        return "no place in the model"
    if progid in NOT_MOVED:
        return "not moved"
    return "unknown"


def label(progid: str) -> str:
    """What a kind of object is, in words where known, with SCIA's name for an unknown or refused one."""
    known = MOVED_BY_LLSM.get(progid) or FOLLOWS_NODES.get(progid) or REGENERATED.get(progid) or NOT_MOVED.get(progid)
    if known:
        return known
    return f"{KNOWN_BUT_NOT_HANDLED[progid]} ({progid})" if progid in KNOWN_BUT_NOT_HANDLED else progid


def sort(counts: dict[str, int]) -> dict[str, dict[str, int]]:
    """{class: {progid: count}} for every table that holds objects."""
    out: dict[str, dict[str, int]] = {c: {} for c in CLASSES}
    for progid, n in counts.items():
        if n:
            out[classify(progid)][progid] = n
    return out
