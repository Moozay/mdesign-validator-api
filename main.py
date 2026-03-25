from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from models.schemas import ValidationRequest, ValidationResponse
from validators.data_quality import DataQualityValidator

app = FastAPI(
    title="MDesign Validation API",
    description="Data quality validation for MDesign Suite",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def root():
    return {"status": "ok", "service": "MDesign Validation API", "version": "1.0.0"}


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.post("/validate/data-quality", response_model=ValidationResponse)
def validate_data_quality(request: ValidationRequest):
    """
    Run all data quality validation rules against the supplied GeoJSON layers.

    Send a JSON body with this shape:
    {
      "layers": {
        "possible_trench_routes": { "type": "FeatureCollection", "features": [...] },
        "in_crossings":           { "type": "FeatureCollection", "features": [...] },
        "distribution_cables":    { "type": "FeatureCollection", "features": [...] },
        "beschermde_monumenten":  { "type": "FeatureCollection", "features": [...] },
        "in_existing_pipes":      { "type": "FeatureCollection", "features": [...] },
        "primary_distribution_ducts": { ... },
        "distribution_ducts":     { ... },
        "drop_ducts":             { ... },
        "all_layers": [
          { "name": "Layer Name", "features": [...] }
        ]
      }
    }
    """
    validator = DataQualityValidator(request.layers)
    results = validator.run_all()
    return ValidationResponse(results=results)
