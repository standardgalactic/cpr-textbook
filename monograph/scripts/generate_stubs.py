#!/usr/bin/env python3
"""
generate_stubs.py  —  Create stub .tex files for all CPR chapters.

Run from the cpr-textbook/ root:
    python3 scripts/generate_stubs.py
"""

import os
import textwrap

# (path_without_ext, label, title)
CHAPTERS = [
    # Part I
    ("parts/01-constraint/ch02-histories-trajectories",
     "ch:histories-trajectories", "Histories, Trajectories, and Processes"),
    ("parts/01-constraint/ch03-noun-fallacy",
     "ch:noun-fallacy", "The Noun Fallacy"),
    ("parts/01-constraint/ch04-constraints-before-contents",
     "ch:constraints-before-contents", "Constraints Before Contents"),
    ("parts/01-constraint/ch05-reachability-primitive",
     "ch:reachability-primitive", "Reachability as a Primitive"),
    ("parts/01-constraint/ch06-distinctions",
     "ch:distinctions", "Distinctions and Non-Equivalence"),
    # Part II
    ("parts/02-foundations/part", None, None),  # already has part page
    ("parts/02-foundations/ch07-sets-relations",
     "ch:sets-relations", "Sets, Relations, and State Spaces"),
    ("parts/02-foundations/ch08-probability-measure",
     "ch:probability-measure", "Probability and Measure"),
    ("parts/02-foundations/ch09-information-geometry",
     "ch:information-geometry", "Information Geometry"),
    ("parts/02-foundations/ch10-dynamical-systems",
     "ch:dynamical-systems", "Dynamical Systems"),
    ("parts/02-foundations/ch11-graphs-networks",
     "ch:graphs-networks", "Graphs and Networks"),
    ("parts/02-foundations/ch12-categories-functors",
     "ch:categories-functors", "Categories and Functors"),
    ("parts/02-foundations/ch13-fiber-bundles",
     "ch:fiber-bundles", "Fiber Bundles and Projection"),
    ("parts/02-foundations/ch14-reachability-geometry",
     "ch:reachability-geometry", "Reachability Geometry"),
    ("parts/02-foundations/ch15-constraint-fields",
     "ch:constraint-fields-math", "Constraint Fields"),
]

# All remaining parts as (part_dir, part_label, part_title, [(file, label, title)])
PARTS = [
    ("parts/03-admissibility", "part:admissibility", "Admissibility Geometry", [
        ("ch16-admissibility-manifolds", "ch:admissibility-manifolds", "Admissibility Manifolds"),
        ("ch17-fisher-geometry",         "ch:fisher-geometry",         "Fisher Geometry"),
        ("ch18-semantic-curvature",      "ch:semantic-curvature",      "Semantic Curvature"),
        ("ch19-projection-collapse",     "ch:projection-collapse",     "Projection Collapse"),
        ("ch20-inverse-geometry",        "ch:inverse-geometry",        "Inverse Geometry"),
        ("ch21-hidden-curvature",        "ch:hidden-curvature",        "Hidden Curvature"),
        ("ch22-reconstruction",          "ch:reconstruction",          "Reconstruction Problems"),
    ]),
    ("parts/04-compression", "part:compression", "Compression and Memory", [
        ("ch23-histories-compression",   "ch:histories-compression",   "Histories and Compression"),
        ("ch24-sufficient-statistics",   "ch:sufficient-statistics",   "Sufficient Statistics"),
        ("ch25-reconstruction-operators","ch:reconstruction-operators","Reconstruction Operators"),
        ("ch26-stability-theory",        "ch:stability-theory",        "Stability Theory"),
        ("ch27-memory-compressed-history","ch:memory-compressed-history","Memory as Compressed History"),
        ("ch28-counterfactual-recovery", "ch:counterfactual-recovery", "Counterfactual Recovery"),
        ("ch29-alternative-histories",   "ch:alternative-histories",   "Alternative Histories"),
        ("ch30-geometry-forgetting",     "ch:geometry-forgetting",     "The Geometry of Forgetting"),
    ]),
    ("parts/05-cognition", "part:cognition", "Cognition", [
        ("ch31-perception-projection",   "ch:perception-projection",   "Perception as Projection"),
        ("ch32-belief-manifolds",        "ch:belief-manifolds",        "Belief Manifolds"),
        ("ch33-constraint-guided-inference","ch:constraint-inference", "Constraint-Guided Inference"),
        ("ch34-memory-fields",           "ch:memory-fields",           "Memory Fields"),
        ("ch35-ecphory-retrieval",       "ch:ecphory-retrieval",       "Ecphory and Retrieval"),
        ("ch36-consciousness-reachability","ch:consciousness",         "Consciousness as Reachability"),
        ("ch37-self-models",             "ch:self-models",             "Self Models"),
        ("ch38-synthetic-cognition",     "ch:synthetic-cognition",     "Synthetic Cognition"),
    ]),
    ("parts/06-language", "part:language", "Language and Meaning", [
        ("ch39-meaning-constraint",      "ch:meaning-constraint",      "Meaning as Constraint"),
        ("ch40-distinctions-categories", "ch:distinctions-categories", "Distinctions and Categories"),
        ("ch41-semantic-reachability",   "ch:semantic-reachability",   "Semantic Reachability"),
        ("ch42-projection-failure",      "ch:projection-failure",      "Projection Failure"),
        ("ch43-gesture-before-symbol",   "ch:gesture-before-symbol",   "Gesture Before Symbol"),
        ("ch44-language-compression",    "ch:language-compression",    "Language as Compression"),
        ("ch45-communication-constraint-alignment","ch:communication-alignment","Communication as Constraint Alignment"),
        ("ch46-document-geometry",       "ch:document-geometry",       "Document Geometry"),
    ]),
    ("parts/07-computation", "part:computation", "Computation", [
        ("ch47-flow-computing",          "ch:flow-computing",          "Flow Computing"),
        ("ch48-markov-boundaries",       "ch:markov-boundaries",       "Markov Boundaries"),
        ("ch49-constraint-preserving-arch","ch:cpa",                   "Constraint-Preserving Architectures"),
        ("ch50-multiagent",              "ch:multiagent",              "Multi-Agent Systems"),
        ("ch51-parliament-plenum",       "ch:parliament-plenum",       "Parliament on a Plenum"),
        ("ch52-distinction-centered",    "ch:distinction-centered",    "Distinction-Centred Computation"),
        ("ch53-admissibility-auditors",  "ch:admissibility-auditors",  "Admissibility Auditors"),
        ("ch54-repair-operators",        "ch:repair-operators",        "Repair Operators"),
    ]),
    ("parts/08-biological", "part:biological", "Biological Systems", [
        ("ch55-organisms-constraint",    "ch:organisms-constraint",    "Organisms as Constraint Systems"),
        ("ch56-fungal-networks",         "ch:fungal-networks",         "Fungal Networks"),
        ("ch57-morphogenesis",           "ch:morphogenesis",           "Morphogenesis"),
        ("ch58-ecological-reachability", "ch:ecological-reachability", "Ecological Reachability"),
        ("ch59-distributed-intelligence","ch:distributed-intelligence","Distributed Intelligence"),
        ("ch60-evolutionary-repair",     "ch:evolutionary-repair",     "Evolutionary Repair"),
        ("ch61-biological-compression",  "ch:biological-compression",  "Biological Compression"),
    ]),
    ("parts/09-institutions", "part:institutions", "Institutions and Society", [
        ("ch62-collective-belief",       "ch:collective-belief",       "Collective Belief Systems"),
        ("ch63-institutional-memory",    "ch:institutional-memory",    "Institutional Memory"),
        ("ch64-legibility-projection",   "ch:legibility-projection",   "Legibility and Projection"),
        ("ch65-repair-theory",           "ch:repair-theory",           "Repair Theory"),
        ("ch66-fiscal-reachability",     "ch:fiscal-reachability",     "Fiscal Reachability"),
        ("ch67-governance-constraint",   "ch:governance-constraint",   "Governance as Constraint Management"),
        ("ch68-coordination-geometry",   "ch:coordination-geometry",   "Coordination Geometry"),
        ("ch69-collapse-failure",        "ch:collapse-failure",        "Collapse and Failure"),
    ]),
    ("parts/10-physics", "part:physics", "Physics and Cosmology", [
        ("ch70-constraint-fields",       "ch:constraint-fields-phys",  "Constraint Fields"),
        ("ch71-scalar-capacity",         "ch:scalar-capacity",         "Scalar Capacity Fields"),
        ("ch72-transport-fields",        "ch:transport-fields",        "Transport Fields"),
        ("ch73-entropy-fields",          "ch:entropy-fields",          "Entropy Fields"),
        ("ch74-lamphrodyne-relaxation",  "ch:lamphrodyne",             "Lamphrodyne Relaxation"),
        ("ch75-cosmological-reachability","ch:cosmological-reachability","Cosmological Reachability"),
        ("ch76-falling-universes",       "ch:falling-universes",       "Falling Universes"),
        ("ch77-reconstruction-cosmological","ch:reconstruction-cosmo", "Reconstruction from Cosmological Signals"),
    ]),
    ("parts/11-ai", "part:ai", "Artificial Intelligence", [
        ("ch78-foundation-models",       "ch:foundation-models",       "Foundation Models"),
        ("ch79-projection-architectures","ch:projection-architectures","Projection Architectures"),
        ("ch80-distinction-collapse",    "ch:distinction-collapse",    "Distinction Collapse in LLMs"),
        ("ch81-multimodal-reasoning",    "ch:multimodal-reasoning",    "Multimodal Reasoning"),
        ("ch82-visual-chain-of-thought", "ch:visual-cot",              "Visual Chain of Thought"),
        ("ch83-constraint-preserving-ai","ch:cp-ai",                   "Constraint-Preserving AI"),
        ("ch84-synthetic-minds",         "ch:synthetic-minds",         "Synthetic Minds"),
    ]),
    ("parts/12-unification", "part:unification", "Unification", [
        ("ch85-general-projection",      "ch:general-projection",      "A General Theory of Projection"),
        ("ch86-general-repair",          "ch:general-repair",          "A General Theory of Repair"),
        ("ch87-reachability-domains",    "ch:reachability-domains",    "Reachability Across Domains"),
        ("ch88-constraint-primitive",    "ch:constraint-primitive",    "Constraint as Ontological Primitive"),
        ("ch89-geometry-meaning",        "ch:geometry-meaning",        "The Geometry of Meaning"),
        ("ch90-open-problems",           "ch:open-problems",           "Open Problems"),
        ("ch91-future-directions",       "ch:future-directions",       "Future Directions"),
        ("ch92-constraint-first-science","ch:constraint-first-science","Toward a Constraint-First Science"),
    ]),
]

BACK = [
    ("back/appendix-a-rsvp-formal",     "app:rsvp",     "Formal RSVP Specification"),
    ("back/appendix-b-hydra-categorical","app:hydra",    r"Categorical Structure of \HYDRA"),
    ("back/appendix-c-clio-mem8",        "app:clio-mem8",r"\CLIO\ and \MEMVIII"),
    ("back/appendix-d-spherepop",        "app:spherepop",r"\Spherepop\ Event Calculus"),
    ("back/appendix-e-notation-index",   "app:notation", "Notation Index"),
    ("back/colophon",                    None,           None),
]

CHAPTER_STUB = r"""\chapter{{{title}}}
\label{{{label}}}

% TODO: Write this chapter.
\begin{{quote}}
  \textit{{[Stub chapter — to be expanded.]}}
\end{{quote}}
"""

PART_STUB = r"""\part{{{title}}}
\label{{{label}}}

\thispagestyle{{part}}

\noindent
[Part introduction — to be written.]

\cleardoublepage
"""

APPENDIX_STUB = r"""\chapter{{{title}}}
\label{{{label}}}

% TODO: Write this appendix.
"""

COLOPHON = r"""\chapter*{Colophon}

This book was typeset with Lua\LaTeX\ using the TeX Gyre Pagella
typeface family.  Mathematical notation uses \texttt{unicode-math}
with the corresponding TeX Gyre Pagella Math font.
All diagrams were composed in Ti\textit{k}Z.

The source code is maintained at
\url{https://github.com/standardgalactic/cpr-textbook}.
"""

def write_if_absent(path, content):
    if os.path.exists(path + ".tex"):
        print(f"  [skip]  {path}.tex")
        return
    with open(path + ".tex", "w") as f:
        f.write(content)
    print(f"  [new]   {path}.tex")


def main():
    # Part stubs (02 foundations — the part page for 01 is hand-written)
    for part_dir, part_label, part_title, chapters in PARTS:
        part_path = os.path.join(part_dir, "part")
        write_if_absent(part_path,
                        PART_STUB.format(title=part_title, label=part_label))
        for fname, ch_label, ch_title in chapters:
            ch_path = os.path.join(part_dir, fname)
            write_if_absent(ch_path,
                            CHAPTER_STUB.format(title=ch_title, label=ch_label))

    # Back matter
    for path, label, title in BACK:
        if label is None:
            write_if_absent(path, COLOPHON)
        else:
            write_if_absent(path,
                            APPENDIX_STUB.format(title=title, label=label))

    print("\nDone.")


if __name__ == "__main__":
    main()
