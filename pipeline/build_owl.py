"""
build_owl.py
=============================================================================
Builds the OWL files in ../owl/ that put the ChE knowledge graph (reference
ontology) and the OBE curriculum ontology into one queryable model.

    owl/che-obe-core.owl     schema (TBox). Seeded once by this script with
                             --seed-core, then HAND-EDITED IN PROTEGE. This
                             script never overwrites it unless --force.
    owl/che-knowledge.owl    generated: Knowledge Area -> Knowledge Unit ->
                             Topic individuals, from reference_ontology.json
    owl/che-mapping.owl      generated: Course -> Knowledge Unit mappings
                             (Bloom level, depth, confidence, evidence), from
                             claude_extraction.json
    owl/che-full.owl         static: imports everything above plus
                             pipeline/che_curriculum.owl. Open THIS in Protege.
    owl/catalog-v001.xml     static: lets Protege resolve the imports locally

All terms share one namespace with che_curriculum.owl
(http://nust.edu.pk/scme/che-curriculum-ontology#), so Course, CLO, PLO and
TaxonomyLevel individuals line up across the files without any mapping.

Naming note: che_curriculum.owl already has a class `KnowledgeArea` for the
free-text concepts extracted by excel_to_json.py. The reference ontology's
areas are therefore `ReferenceKnowledgeArea`; `KnowledgeUnit` and `Topic` are
unambiguous.

Run from Curriculum_Review/:
    venv\\Scripts\\python.exe ChE_Department\\pipeline\\build_owl.py
    venv\\Scripts\\python.exe ChE_Department\\pipeline\\build_owl.py --check
    (--check loads che-full with che_curriculum.owl, runs every query in
     owl/queries/ and, if Java is found, the HermiT reasoner.)
=============================================================================
"""

import argparse
import json
import os
import sys
from pathlib import Path

import owlready2
from owlready2 import (
    Thing, ObjectProperty, DataProperty, FunctionalProperty,
    get_ontology, onto_path, default_world, sync_reasoner, AllDisjoint,
)

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
OWL_DIR = REPO / "owl"

NS = "http://nust.edu.pk/scme/che-curriculum-ontology#"
CORE_IRI = "http://nust.edu.pk/scme/che-obe-core"
KNOWLEDGE_IRI = "http://nust.edu.pk/scme/che-knowledge"
MAPPING_IRI = "http://nust.edu.pk/scme/che-mapping"
CURRICULUM_IRI = "http://nust.edu.pk/scme/che-curriculum-ontology"

sys.path.insert(0, str(HERE))
import build_curriculum_ontology as bco  # noqa: E402
from build_curriculum_ontology import build_schema, TAXONOMY_LEVELS, slugify  # noqa: E402

# "Apply" -> "C-3", "Valuing" -> "A-3", ... (level names are unique across domains)
LEVEL_CODE = {
    name.lower(): f"{letter}-{rank}"
    for letter, info in TAXONOMY_LEVELS.items()
    for rank, name in info["levels"].items()
}


# ---------------------------------------------------------------------------
# Core schema (seed once, then Protege owns it)
# ---------------------------------------------------------------------------
def build_knowledge_schema(ns, core):
    with ns:
        class ReferenceKnowledgeArea(Thing):
            comment = ["Area of the discipline-level ChE reference ontology (KA-xx)."]

        class KnowledgeUnit(Thing):
            comment = ["Coherent teachable block (KU-xx.yy), following the ACM/IEEE KA/KU scheme."]

        class Topic(Thing):
            comment = ["Individual item within a Knowledge Unit (T-xx.yy.zz)."]

        class CourseUnitMapping(Thing):
            comment = ["Reified Course -> KnowledgeUnit link carrying Bloom level, depth, confidence and evidence."]

        disjoint = [ReferenceKnowledgeArea, KnowledgeUnit, Topic, CourseUnitMapping,
                    core.Course, core.CLO, core.PLO, core.TaxonomyLevel]

        class hasUnit(ReferenceKnowledgeArea >> KnowledgeUnit): pass
        class unitInArea(KnowledgeUnit >> ReferenceKnowledgeArea, FunctionalProperty):
            inverse_property = hasUnit
        class hasTopic(KnowledgeUnit >> Topic): pass
        class topicInUnit(Topic >> KnowledgeUnit, FunctionalProperty):
            inverse_property = hasTopic
        class expectedTaxonomyLevel(KnowledgeUnit >> core.TaxonomyLevel, FunctionalProperty): pass

        class courseCoversUnit(core.Course >> KnowledgeUnit):
            comment = ["Shortcut for any CourseUnitMapping between the two."]
        class mappingCourse(CourseUnitMapping >> core.Course, FunctionalProperty): pass
        class mappingUnit(CourseUnitMapping >> KnowledgeUnit, FunctionalProperty): pass
        class mappingTaxonomyLevel(CourseUnitMapping >> core.TaxonomyLevel, FunctionalProperty): pass

        class kId(Thing >> str, FunctionalProperty):
            comment = ["Reference-ontology id, e.g. KA-03, KU-03.02, T-03.02.04."]
        class kName(Thing >> str, FunctionalProperty): pass
        class kDescription(Thing >> str, FunctionalProperty): pass
        class isCoreUnit(KnowledgeUnit >> bool, FunctionalProperty): pass
        class displayOrder(ReferenceKnowledgeArea >> int, FunctionalProperty): pass
        class mappingDepth(CourseUnitMapping >> str, FunctionalProperty):
            comment = ["primary / secondary / ... as given by the extraction."]
        class mappingConfidence(CourseUnitMapping >> float, FunctionalProperty): pass
        class mappingEvidence(CourseUnitMapping >> str, FunctionalProperty): pass
        class validationStatus(Thing >> str, FunctionalProperty):
            comment = ["pending_validation until faculty review."]

    return disjoint


def seed_core(force: bool):
    path = OWL_DIR / "che-obe-core.owl"
    if path.exists() and not force:
        print(f"{path.name} exists - leaving it alone (it is edited in Protege). Use --force to reseed.")
        return
    core = get_ontology(CORE_IRI)
    ns = core.get_namespace(NS)
    # owlready2's AllDisjoint picks the *namespace* (not the ontology) when called inside a
    # with namespace: block and then fails, so defer the axioms and add them afterwards.
    deferred = []
    bco.AllDisjoint = deferred.append
    build_schema(ns)
    deferred.append(build_knowledge_schema(ns, ns))
    for entities in deferred:
        AllDisjoint(entities, ontology=core)
    core.metadata.comment.append(
        "Schema for the ChE curriculum ontology: OBE layer (Course, CLO, PLO, TaxonomyLevel, "
        "Semester, Program) and knowledge layer (ReferenceKnowledgeArea, KnowledgeUnit, Topic). "
        "Seeded by pipeline/build_owl.py; maintained by hand in Protege."
    )
    core.save(file=str(path), format="rdfxml")
    print(f"Seeded {path}")


def load_core():
    onto_path.insert(0, str(OWL_DIR))
    core = get_ontology(CORE_IRI).load()
    return core, core.get_namespace(NS)


def kslug(kid: str) -> str:
    """KU-03.02 -> KU-03_02 (slugify alone would drop the dots and blur ids)."""
    return slugify(str(kid).replace(".", "_"))


# ---------------------------------------------------------------------------
# Generated individuals
# ---------------------------------------------------------------------------
def taxonomy_ref(ns, target, level_name, warn):
    if not level_name:
        return None
    code = LEVEL_CODE.get(str(level_name).strip().lower())
    if code is None:
        warn.add(str(level_name))
        return None
    # Individuals Taxonomy_C-3 etc. are defined in che_curriculum.owl; refer by IRI.
    t = ns.TaxonomyLevel(f"Taxonomy_{code}", namespace=target)
    return t


def build_knowledge(core, ns, ref):
    kn = get_ontology(KNOWLEDGE_IRI)
    kn.imported_ontologies.append(core)
    kns = kn.get_namespace(NS)
    unknown, counts = set(), [0, 0, 0]
    for area in ref["areas"]:
        a = ns.ReferenceKnowledgeArea(kslug(area["id"]), namespace=kns)
        a.kId, a.kName = area["id"], area["name"]
        a.kDescription = area.get("description", "")
        if area.get("order") is not None:
            a.displayOrder = int(area["order"])
        counts[0] += 1
        for unit in area.get("units", []):
            u = ns.KnowledgeUnit(kslug(unit["id"]), namespace=kns)
            u.kId, u.kName = unit["id"], unit["name"]
            u.kDescription = unit.get("description", "")
            u.isCoreUnit = bool(unit.get("core", False))
            u.unitInArea = a
            lvl = taxonomy_ref(ns, kns, unit.get("expected_bloom"), unknown)
            if lvl is not None:
                u.expectedTaxonomyLevel = lvl
            counts[1] += 1
            for topic in unit.get("topics", []):
                t = ns.Topic(kslug(topic["id"]), namespace=kns)
                t.kId, t.kName = topic["id"], topic["name"]
                t.kDescription = topic.get("description", "")
                t.topicInUnit = u
                counts[2] += 1
    kn.metadata.comment.append(
        f"Generated by build_owl.py from reference_ontology.json "
        f"(status: {ref.get('status', '?')}; provenance: {ref.get('provenance', '?')[:200]})"
    )
    if unknown:
        print(f"[WARN] unrecognised expected_bloom values: {sorted(unknown)}")
    print(f"Knowledge: {counts[0]} areas, {counts[1]} units, {counts[2]} topics")
    return kn


def build_mapping(core, ns, kn, ext):
    mp = get_ontology(MAPPING_IRI)
    mp.imported_ontologies.append(kn)
    mns = mp.get_namespace(NS)
    unknown, n, missing_units = set(), 0, set()
    status = ext.get("status", "pending_validation")
    for c in ext["courses"]:
        course = ns.Course(slugify(c["code"]), namespace=mns)
        for m in c.get("mapped", []):
            uid = m["unit_id"]
            unit = ns.KnowledgeUnit(kslug(uid), namespace=mns)
            if unit.kId is None:
                missing_units.add(uid)
            mapping = ns.CourseUnitMapping(kslug(f"MAP_{c['code']}_{uid}"), namespace=mns)
            mapping.mappingCourse, mapping.mappingUnit = course, unit
            course.courseCoversUnit.append(unit)
            lvl = taxonomy_ref(ns, mns, m.get("bloom_level"), unknown)
            if lvl is not None:
                mapping.mappingTaxonomyLevel = lvl
            if m.get("depth"):
                mapping.mappingDepth = str(m["depth"])
            if m.get("confidence") is not None:
                mapping.mappingConfidence = float(m["confidence"])
            if m.get("evidence"):
                mapping.mappingEvidence = str(m["evidence"])
            mapping.validationStatus = status
            n += 1
    mp.metadata.comment.append(
        f"Generated by build_owl.py from claude_extraction.json ({ext.get('method', '?')}; status: {status})"
    )
    if unknown:
        print(f"[WARN] unrecognised bloom_level values: {sorted(unknown)}")
    if missing_units:
        print(f"[WARN] mappings to unit ids not in the reference: {sorted(missing_units)}")
    print(f"Mapping: {len(ext['courses'])} courses, {n} course-unit mappings")
    return mp


# ---------------------------------------------------------------------------
# --check: load everything, run the queries, optionally the reasoner
# ---------------------------------------------------------------------------
def find_java():
    for cand in (os.environ.get("JAVA_EXE"),
                 r"C:\Tools\Protege-5.6.9\jre\bin\java.exe",
                 r"K:\My Drive\Work\Admin\OBE\Protege-5.6.9\jre\bin\java.exe"):
        if cand and Path(cand).exists():
            return cand
    return None


def check():
    with open(REPO / "pipeline" / "che_curriculum.owl", "rb") as fh:  # file name differs from its IRI
        get_ontology(CURRICULUM_IRI).load(fileobj=fh)
    onto_path.insert(0, str(OWL_DIR))
    for iri in (CORE_IRI, KNOWLEDGE_IRI, MAPPING_IRI):
        get_ontology(iri).load()
    print(f"Loaded {len(list(default_world.individuals()))} individuals in total.\n")

    for q in sorted((OWL_DIR / "queries").glob("*.rq")):
        try:
            rows = list(default_world.sparql(q.read_text(encoding="utf-8")))
            print(f"== {q.name}: {len(rows)} rows")
            for r in rows[:5]:
                print("   ", [getattr(x, "name", x) for x in r])
        except Exception as e:  # noqa: BLE001
            print(f"== {q.name}: FAILED - {e}")

    java = find_java()
    if java:
        owlready2.JAVA_EXE = java
        try:
            with default_world:
                sync_reasoner(infer_property_values=False, debug=0)
            print("\nHermiT: consistent.")
        except Exception as e:  # noqa: BLE001
            print(f"\nHermiT: PROBLEM - {e}")
    else:
        print("\nHermiT skipped: no Java found (set JAVA_EXE, or run the reasoner in Protege).")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed-core", action="store_true", help="write owl/che-obe-core.owl if it does not exist")
    ap.add_argument("--force", action="store_true", help="with --seed-core: overwrite an existing core (loses Protege edits)")
    ap.add_argument("--check", action="store_true", help="load che-full, run owl/queries/*.rq and HermiT")
    ap.add_argument("--reference", type=Path, default=HERE / "reference_ontology.json")
    ap.add_argument("--extraction", type=Path, default=HERE / "claude_extraction.json")
    args = ap.parse_args()

    OWL_DIR.mkdir(exist_ok=True)
    if args.check:
        check()
        return
    if args.seed_core:
        seed_core(args.force)
        return

    core, ns = load_core()
    ref = json.loads(args.reference.read_text(encoding="utf-8"))
    ext = json.loads(args.extraction.read_text(encoding="utf-8"))
    kn = build_knowledge(core, ns, ref)
    mp = build_mapping(core, ns, kn, ext)
    kn.save(file=str(OWL_DIR / "che-knowledge.owl"), format="rdfxml")
    mp.save(file=str(OWL_DIR / "che-mapping.owl"), format="rdfxml")
    print(f"Saved che-knowledge.owl and che-mapping.owl to {OWL_DIR}")


if __name__ == "__main__":
    main()
