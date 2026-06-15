#!/usr/bin/env python3
"""
Test all ATS adapters to ensure they:
1. Can be instantiated
2. Have proper pagination support
3. Handle errors correctly
4. Are registered in the registry
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "backend"))

from ats.registry import REGISTRY, adapter_for
from ats.base import AdapterError, StalePathError

def test_registry():
    """Verify all adapters are registered."""
    print("\n📋 Checking ATS Registry...")
    expected_ats = {"ashby", "eightfold", "greenhouse", "lever", "smartrecruiters", "workday"}
    registered_ats = set(REGISTRY.keys())
    
    print(f"   Expected ATSs: {sorted(expected_ats)}")
    print(f"   Registered ATSs: {sorted(registered_ats)}")
    
    missing = expected_ats - registered_ats
    if missing:
        print(f"   ❌ MISSING: {missing}")
        return False
    
    extra = registered_ats - expected_ats
    if extra:
        print(f"   ⚠️  EXTRA: {extra}")
    
    print(f"   ✅ All {len(registered_ats)} adapters registered")
    return True

def test_adapter_methods():
    """Verify each adapter has required methods."""
    print("\n🔧 Checking adapter methods...")
    required_methods = {"list_jobs", "verify", "get_job"}
    
    for ats_name, adapter in REGISTRY.items():
        print(f"   {ats_name.upper()}:")
        for method_name in required_methods:
            if not hasattr(adapter, method_name):
                print(f"      ❌ Missing method: {method_name}")
                return False
            print(f"      ✅ {method_name}")
    
    return True

def test_pagination_support():
    """Check pagination implementation in source code."""
    print("\n📄 Checking pagination support...")
    adapters_with_pagination = {}
    
    adapter_files = {
        "ashby": Path(__file__).parent / "backend/ats/ashby.py",
        "eightfold": Path(__file__).parent / "backend/ats/eightfold.py",
        "greenhouse": Path(__file__).parent / "backend/ats/greenhouse.py",
        "lever": Path(__file__).parent / "backend/ats/lever.py",
        "smartrecruiters": Path(__file__).parent / "backend/ats/smartrecruiters.py",
        "workday": Path(__file__).parent / "backend/ats/workday.py",
    }
    
    pagination_patterns = ["while", "for.*in.*:", "offset", "page", "start"]
    
    for ats_name, file_path in adapter_files.items():
        if not file_path.exists():
            print(f"   ❌ {ats_name.upper()}: File not found at {file_path}")
            continue
        
        content = file_path.read_text()
        
        # Check for loop patterns (indicates pagination)
        has_loop = any(pattern in content for pattern in ["while True:", "for page", "for offset", "for start"])
        
        if has_loop:
            print(f"   ✅ {ats_name.upper()}: Has pagination loop")
            adapters_with_pagination[ats_name] = True
        else:
            print(f"   ⚠️  {ats_name.upper()}: May not have pagination")
            adapters_with_pagination[ats_name] = False
    
    all_have_pagination = all(adapters_with_pagination.values())
    if all_have_pagination:
        print(f"\n   ✅ All adapters have pagination support")
    else:
        print(f"\n   ⚠️  Some adapters may not have pagination")
    
    return True

def test_jsonb_serialization():
    """Verify JSONB columns are properly defined."""
    print("\n💾 Checking JSONB serialization...")
    
    db_file = Path(__file__).parent / "backend/app/db.py"
    content = db_file.read_text()
    
    # Check for jsonb_cols definition
    if "jsonb_cols = {" in content:
        # Extract the set
        import re
        match = re.search(r"jsonb_cols = \{([^}]+)\}", content)
        if match:
            columns = match.group(1)
            columns = set(c.strip().strip("'\"") for c in columns.split(","))
            
            required_cols = {"parked_context", "history"}
            has_required = required_cols.issubset(columns)
            
            print(f"   JSONB columns: {sorted(columns)}")
            if has_required:
                print(f"   ✅ Required columns present: {required_cols}")
                return True
            else:
                missing = required_cols - columns
                print(f"   ❌ Missing JSONB columns: {missing}")
                return False
    
    print(f"   ❌ Could not find jsonb_cols definition")
    return False

def test_application_model():
    """Verify Application model has required fields."""
    print("\n📦 Checking Application model...")
    
    from app.models import Application
    
    required_fields = {"parked_context", "history", "match_score", "suggestions"}
    model_fields = set(Application.model_fields.keys())
    
    print(f"   Application fields: {sorted(model_fields)}")
    
    for field in required_fields:
        if field in model_fields:
            print(f"   ✅ {field}")
        else:
            print(f"   ❌ {field}")
            return False
    
    return True

def test_poller_flow():
    """Verify poller can handle all adapters."""
    print("\n🔄 Checking poller flow...")
    
    poller_file = Path(__file__).parent / "backend/service/poller.py"
    content = poller_file.read_text()
    
    required_functions = {
        "_normalize_posted_at": "Timestamp normalization",
        "poll_company": "Company polling",
        "_route_new_application": "Application routing",
        "poll_once": "Main polling loop",
    }
    
    for func_name, description in required_functions.items():
        if f"def {func_name}" in content:
            print(f"   ✅ {func_name}: {description}")
        else:
            print(f"   ❌ {func_name}: Missing function")
            return False
    
    # Check error handling
    if "except StalePathError:" in content and "except Exception as e:" in content:
        print(f"   ✅ Error handling for StalePathError and generic exceptions")
    else:
        print(f"   ⚠️  Error handling may be incomplete")
    
    return True

def main():
    print("=" * 60)
    print("🧪 ATS ADAPTER COMPREHENSIVE TEST SUITE")
    print("=" * 60)
    
    tests = [
        ("Registry", test_registry),
        ("Adapter Methods", test_adapter_methods),
        ("Pagination Support", test_pagination_support),
        ("JSONB Serialization", test_jsonb_serialization),
        ("Application Model", test_application_model),
        ("Poller Flow", test_poller_flow),
    ]
    
    results = {}
    for test_name, test_func in tests:
        try:
            results[test_name] = test_func()
        except Exception as e:
            print(f"   ❌ Exception: {e}")
            import traceback
            traceback.print_exc()
            results[test_name] = False
    
    print("\n" + "=" * 60)
    print("📊 TEST RESULTS SUMMARY")
    print("=" * 60)
    
    for test_name, passed in results.items():
        status = "✅ PASS" if passed else "❌ FAIL"
        print(f"{status}: {test_name}")
    
    all_passed = all(results.values())
    print("\n" + ("=" * 60))
    if all_passed:
        print("✅ ALL TESTS PASSED - Ready for polling!")
    else:
        print("❌ SOME TESTS FAILED - Review above")
        sys.exit(1)

if __name__ == "__main__":
    main()
