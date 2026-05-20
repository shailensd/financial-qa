"""
Quick test to verify evaluation setup is correct.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from eval.runner import EvaluationRunner
from app.database import SessionLocal
from app.config import settings

def test_setup():
    """Test that evaluation runner can be initialized."""
    
    print("Testing evaluation setup...")
    print()
    
    # Test 1: Check config
    print("✓ Checking configuration...")
    print(f"  Database URL: {settings.database_url[:30]}...")
    print(f"  Gemini API Key: {'✓ Set' if settings.gemini_api_key else '✗ Missing'}")
    print(f"  Groq API Key: {'✓ Set' if settings.groq_api_key else '✗ Missing'}")
    print(f"  Ollama URL: {settings.ollama_base_url}")
    print()
    
    # Test 2: Initialize runner
    print("✓ Initializing evaluation runner...")
    runner = EvaluationRunner(
        db_session_factory=SessionLocal,
        eval_set_path="eval/evaluation_set_seed.json"
    )
    print(f"  Loaded {len(runner.test_cases)} test cases")
    print()
    
    # Test 3: Show test cases
    print("✓ Test cases loaded:")
    for i, tc in enumerate(runner.test_cases, 1):
        print(f"  {i}. [{tc['category']}] {tc['question'][:50]}...")
    print()
    
    print("=" * 60)
    print("✅ Setup looks good! You can now run:")
    print()
    print("  python run_evaluation.py")
    print()
    print("or")
    print()
    print("  python run_evaluation_simple.py gemini")
    print("=" * 60)


if __name__ == "__main__":
    try:
        test_setup()
    except Exception as e:
        print(f"❌ Setup test failed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
