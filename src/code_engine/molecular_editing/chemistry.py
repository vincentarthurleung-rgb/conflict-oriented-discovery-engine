"""Graph diagnostics only: parseability confers no chemical or review authority."""
from __future__ import annotations

from rdkit import Chem, rdBase


def check_structures(record):
    reports = []
    for item in record["species"]:
        status = "unresolved"
        details = []
        if item.get("smiles"):
            mol = Chem.MolFromSmiles(item["smiles"])
            status = "parseable_not_chemically_verified" if mol is not None else "invalid_smiles"
            if mol is not None and item.get("mapped_smiles"):
                mapped = Chem.MolFromSmiles(item["mapped_smiles"])
                if mapped is None:
                    details.append("invalid_mapped_smiles")
                else:
                    maps = [a.GetAtomMapNum() for a in mapped.GetAtoms() if a.GetAtomMapNum()]
                    if len(maps) != len(set(maps)):
                        details.append("duplicate_atom_map_within_species")
                    for atom in mapped.GetAtoms():
                        atom.SetAtomMapNum(0)
                    if Chem.MolToSmiles(mapped) != Chem.MolToSmiles(mol):
                        details.append("mapped_plain_structure_mismatch")
        reports.append({"species_id": item["species_id"], "status": status, "issues": details})
    return {"toolkit": "RDKit", "version": rdBase.rdkitVersion, "chemical_correctness_verified": False,
            "stability_verified": False, "synthesizability_verified": False,
            "structure_reports": reports}


def mapped_graph_difference(reaction_smiles):
    """Only accept supplied fully mapped graphs. No name/OCR-to-SMILES conversion.

    Returned values are a computed candidate, not an atom-origin or mechanism claim.
    """
    left, right = reaction_smiles.split(">>")
    def graph(text):
        mol = Chem.MolFromSmiles(text)
        if mol is None:
            raise ValueError("invalid mapped graph")
        atoms, bonds = {}, {}
        for atom in mol.GetAtoms():
            key = atom.GetAtomMapNum()
            if not key or key in atoms:
                raise ValueError("all atoms require unique positive map numbers")
            atoms[key] = atom.GetAtomicNum()
        for bond in mol.GetBonds():
            pair = tuple(sorted((bond.GetBeginAtom().GetAtomMapNum(), bond.GetEndAtom().GetAtomMapNum())))
            bonds[pair] = str(bond.GetBondType()).lower()
        return atoms, bonds
    la, lb = graph(left)
    ra, rb = graph(right)
    if any(la[n] != ra[n] for n in la.keys() & ra.keys()):
        raise ValueError("element identity changed under conserved atom map")
    def bond(pair, order):
        return {"atom_maps": list(pair), "order": order}
    return {"removed_atom_maps": sorted(la.keys() - ra.keys()),
            "introduced_atom_maps": sorted(ra.keys() - la.keys()),
            "broken_bonds": [bond(p, lb[p]) for p in sorted(lb.keys() - rb.keys())],
            "formed_bonds": [bond(p, rb[p]) for p in sorted(rb.keys() - lb.keys())],
            "changed_bonds": [{"before": bond(p, lb[p]), "after": bond(p, rb[p])}
                              for p in sorted(lb.keys() & rb.keys()) if lb[p] != rb[p]],
            "claim_kind": "derived", "status": "computed_candidate_pending_review"}
