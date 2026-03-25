from shapely.geometry import shape
from shapely.strtree import STRtree

VALID_SUBTYPES = [
    "Doorsteek (1m diep)",
    "Doorsteek (wachthuis)",
    "Dummy",
    "Gestuurde boring",
    "In berm",
    "In berm (synergie)",
    "Monoliete verharding",
    "Monoliete verharding (synergie)",
    "Niet-monoliete verharding",
    "Niet-monoliete verharding (synergie)",
    "Existing",
    "Existing pipes",
    "Existing Pipes",
]


class DataQualityValidator:
    def __init__(self, layers):
        self.layers = layers

    # ------------------------------------------------------------------ helpers

    def _features(self, attr: str):
        layer = getattr(self.layers, attr, None)
        return layer.features if layer else []

    def _props(self, feature: dict) -> dict:
        return feature.get("properties") or {}

    def _geom(self, feature: dict):
        geom_dict = feature.get("geometry")
        if not geom_dict:
            return None
        try:
            return shape(geom_dict)
        except Exception:
            return None

    # ------------------------------------------------------------------ rules

    def validate_subtype(self):
        """DATA_Q_001 — SUBTYPE must be filled and exist in the known list."""
        violations = []

        checks = [
            ("possible_trench_routes", "Possible trench routes"),
            ("in_crossings", "IN_Crossings"),
        ]

        for attr, layer_name in checks:
            for i, feat in enumerate(self._features(attr)):
                props = self._props(feat)
                raw = props.get("SUBTYPE")
                subtype = str(raw).strip() if raw is not None else ""

                if not subtype or subtype not in VALID_SUBTYPES:
                    violations.append({
                        "violation_type": "subtype_empty" if not subtype else "subtype_invalid",
                        "feature_id": i,
                        "layer_name": layer_name,
                        "subtype": subtype or "EMPTY",
                        "geometry": feat.get("geometry"),
                        "violation_reason": (
                            "SUBTYPE is empty or missing"
                            if not subtype
                            else f"SUBTYPE '{subtype}' is not in the known subtypes list"
                        ),
                    })

                elif layer_name == "IN_Crossings" and subtype == "Doorsteek (1m diep)":
                    # Extra length check
                    length = None
                    raw_len = props.get("LENGTH")
                    if raw_len is not None:
                        try:
                            length = float(raw_len)
                        except (ValueError, TypeError):
                            pass
                    if not length:
                        geom = self._geom(feat)
                        if geom:
                            length = geom.length

                    if length and length > 8:
                        violations.append({
                            "violation_type": "subtype_length_exceeded",
                            "feature_id": i,
                            "layer_name": layer_name,
                            "subtype": subtype,
                            "geometry": feat.get("geometry"),
                            "violation_reason": (
                                f"SUBTYPE '{subtype}' exceeds maximum length of 8m "
                                f"(actual: {length:.2f}m). Should be 'Gestuurde boring'"
                            ),
                        })

        count = len(violations)
        message = f"Found {count} features with missing or invalid Subtype." if count else "No violations found."
        return self._result("DATA_Q_001", "Subtype must be filled in correctly and exist in known list", violations, message)

    def validate_unlocked_feature(self):
        """DATA_Q_003 — All features must be locked."""
        violations = []
        total = 0

        for layer_data in (self.layers.all_layers or []):
            layer_name = layer_data.get("name", "Unknown")
            unlocked = 0

            for feat in layer_data.get("features", []):
                props = feat.get("properties") or {}
                locked_val = next(
                    (v for k, v in props.items() if k.upper() == "LOCKED"), None
                )
                # LOCKED is stored as a boolean (True=Unlocked, False=Locked) via QGIS
                # value map. Also handle legacy string representation.
                is_unlocked = (
                    locked_val is True
                    or (isinstance(locked_val, str) and locked_val.strip().lower() == "unlocked")
                )
                if is_unlocked:
                    unlocked += 1
                    total += 1

            if unlocked:
                violations.append({
                    "violation_type": "feature_unlocked",
                    "layer": layer_name,
                    "unlocked_count": unlocked,
                    "violation_reason": f"{layer_name}: {unlocked} unlocked features",
                })

        message = (
            f"Found {total} unlocked features across {len(violations)} layers"
            if total else "All features are locked"
        )
        return self._result("DATA_Q_003", "Features must be Locked", violations, message)

    def validate_facade_protected_monument(self):
        """DATA_Q_002 — Facade cables cannot overlap protected monuments."""
        cable_feats = self._features("distribution_cables")
        monument_feats = self._features("beschermde_monumenten")

        if not cable_feats:
            return self._error("DATA_Q_002", "Distribution Cables layer not found.")
        if not monument_feats:
            return self._error("DATA_Q_002", "Protected Monuments layer not found.")

        # Build spatial index for monuments
        mon_geoms, mon_valid = [], []
        for feat in monument_feats:
            g = self._geom(feat)
            if g:
                mon_geoms.append(g)
                mon_valid.append(feat)

        if not mon_geoms:
            return self._error("DATA_Q_002", "No valid monument geometries found.")

        tree = STRtree(mon_geoms)
        violations = []

        for i, feat in enumerate(cable_feats):
            props = self._props(feat)
            cable_type = props.get("TYPE", "")
            is_facade = cable_type and isinstance(cable_type, str) and (
                "lenient" in cable_type.lower() or "facade" in cable_type.lower()
            )
            if not is_facade:
                continue

            cable_geom = self._geom(feat)
            if not cable_geom:
                continue

            for idx in tree.query(cable_geom):
                if cable_geom.intersects(mon_geoms[idx]):
                    cable_id = props.get("CABLE_ID", i)
                    violations.append({
                        "violation_type": "facade_on_monument",
                        "cable_id": cable_id,
                        "cable_type": cable_type,
                        "geometry": feat.get("geometry"),
                        "violation_reason": f"Facade Cable (ID: {cable_id}) overlaps with a protected monument.",
                    })
                    break

        count = len(violations)
        message = f"Found {count} facade cables on protected monuments." if count else "No violations found."
        return self._result("DATA_Q_002", "Facade cables cannot be placed on protected monuments", violations, message)

    def validate_existing_pipes_trenches(self):
        """DATA_Q_005 — Existing pipes must be on trenches marked 'Existing Pipes'."""
        pipe_feats = self._features("in_existing_pipes")
        trench_feats = self._features("possible_trench_routes")

        if not pipe_feats:
            return self._error("DATA_Q_005", "IN_ExistingPipes layer not found.")
        if not trench_feats:
            return self._error("DATA_Q_005", "Possible trench routes layer not found.")

        pipe_geoms, pipe_valid = [], []
        for feat in pipe_feats:
            g = self._geom(feat)
            if g:
                pipe_geoms.append(g)
                pipe_valid.append(feat)

        if not pipe_geoms:
            return self._error("DATA_Q_005", "No valid pipe geometries found.")

        tree = STRtree(pipe_geoms)
        BUFFER = 4
        MIN_OVERLAP = 5
        violations = []

        for i, feat in enumerate(trench_feats):
            props = self._props(feat)

            if str(props.get("TYPE", "")).strip().lower() == "dummy":
                continue

            subtype = str(props.get("SUBTYPE", "")).strip()
            if subtype.lower() == "existing pipes":
                continue

            trench_geom = self._geom(feat)
            if not trench_geom:
                continue

            buffered = trench_geom.buffer(BUFFER)
            for idx in tree.query(buffered):
                pipe_geom = pipe_geoms[idx]
                if pipe_geom.intersects(buffered):
                    intersection = pipe_geom.intersection(buffered)
                    if not intersection.is_empty and intersection.length > MIN_OVERLAP:
                        pipe_id = self._props(pipe_valid[idx]).get("ID", idx)
                        violations.append({
                            "violation_type": "existing_pipe_wrong_trench_subtype",
                            "feature_id": i,
                            "layer_name": "Possible trench routes",
                            "pipe_id": pipe_id,
                            "trench_subtype": subtype or "EMPTY",
                            "geometry": feat.get("geometry"),
                            "violation_reason": (
                                f"Trench (ID: {i}) runs alongside existing pipe (ID: {pipe_id}) "
                                f"but has SUBTYPE '{subtype}' instead of 'Existing Pipes'"
                            ),
                        })
                        break

        count = len(violations)
        message = (
            f"Found {count} trenches intersecting existing pipes with incorrect SUBTYPE."
            if count else "No violations found."
        )
        return self._result(
            "DATA_Q_005",
            "Existing pipes must be associated with trenches marked as 'Existing Pipes'",
            violations,
            message,
        )

    def validate_layer_feature_count(self):
        """DATA_Q_006 — Critical duct layers must not be empty."""
        checks = [
            ("Primary Distribution Ducts", "primary_distribution_ducts"),
            ("Distribution Ducts", "distribution_ducts"),
            ("Drop Ducts", "drop_ducts"),
        ]

        missing, empty, violations = [], [], []

        for layer_name, attr in checks:
            layer_obj = getattr(self.layers, attr, None)
            if layer_obj is None:
                missing.append(layer_name)
                continue
            if not layer_obj.features:
                empty.append(layer_name)
                violations.append({
                    "violation_type": "ducts_layer_empty",
                    "layer_name": layer_name,
                    "violation_reason": f"Layer '{layer_name}' contains no features",
                })

        if missing:
            return self._error("DATA_Q_006", f"Layers not found: {', '.join(missing)}")

        message = f"Empty layers: {', '.join(empty)}." if empty else "No violations found."
        return self._result("DATA_Q_006", "Duct layers must contain features", violations, message)

    # ------------------------------------------------------------------ runner

    def run_all(self):
        return [
            self.validate_subtype(),
            self.validate_unlocked_feature(),
            self.validate_facade_protected_monument(),
            self._bom_not_applicable(),
            self.validate_existing_pipes_trenches(),
            self.validate_layer_feature_count(),
        ]

    def _bom_not_applicable(self):
        """DATA_Q_004 — BOM file check cannot run in API (no filesystem access)."""
        return self._error(
            "DATA_Q_004",
            "BOM file check requires local filesystem access — run locally to verify."
        )

    # ------------------------------------------------------------------ helpers

    def _result(self, rule_id, description, violations, message):
        abbrev = {
            "Possible trench routes": "PossibleTrench",
            "IN_Crossings": "Crossing",
            "IN_ExistingPipes": "ExistingPipe",
        }
        ids = []
        for v in violations:
            if v.get("unlocked_count") is not None:
                ids.append(f"{v['layer']}: {v['unlocked_count']}")
            elif v.get("cable_id") is not None:
                ids.append(f"Cable_{v['cable_id']}")
            elif v.get("feature_id") is not None:
                ln = v.get("layer_name", "")
                ids.append(f"{abbrev.get(ln, ln)}_{v['feature_id']}")

        return {
            "rule_id": rule_id,
            "description": description,
            "status": "PASS" if not violations else "FAIL",
            "violation_count": len(violations),
            "failed_features": ", ".join(ids),
            "message": message,
        }

    def _error(self, rule_id, message):
        return {
            "rule_id": rule_id,
            "description": "Data Quality validation rule",
            "status": "ERROR",
            "violation_count": 0,
            "failed_features": "",
            "message": message,
        }
