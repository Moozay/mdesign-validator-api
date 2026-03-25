from pydantic import BaseModel
from typing import Dict, List, Optional, Any


class GeoJSONLayer(BaseModel):
    type: str = "FeatureCollection"
    features: List[Dict[str, Any]] = []


class ValidationLayers(BaseModel):
    possible_trench_routes: Optional[GeoJSONLayer] = None
    in_crossings: Optional[GeoJSONLayer] = None
    distribution_cables: Optional[GeoJSONLayer] = None
    beschermde_monumenten: Optional[GeoJSONLayer] = None
    in_existing_pipes: Optional[GeoJSONLayer] = None
    primary_distribution_ducts: Optional[GeoJSONLayer] = None
    distribution_ducts: Optional[GeoJSONLayer] = None
    drop_ducts: Optional[GeoJSONLayer] = None
    # All project layers for the unlocked-features check (DATA_Q_003)
    all_layers: Optional[List[Dict[str, Any]]] = []


class ValidationRequest(BaseModel):
    layers: ValidationLayers


class RuleResult(BaseModel):
    rule_id: str
    description: str
    status: str          # PASS | FAIL | ERROR
    violation_count: int
    failed_features: str
    message: str


class ValidationResponse(BaseModel):
    results: List[RuleResult]
