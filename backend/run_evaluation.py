"""
Run evaluation for FinDoc Intelligence models.

This script runs the evaluation runner against the test set and displays results.
"""

import asyncio
import sys
from pathlib import Path

# Add the backend directory to the path so we can import app modules
sys.path.insert(0, str(Path(__file__).parent))

from eval.runner import EvaluationRunner
from app.database import SessionLocal
from app.config import settings


async def main():
    """Run evaluation for all models."""
    
    print("=" * 80)
    print("FinDoc Intelligence - Evaluation Runner")
    print("=" * 80)
    print()
    
    # Initialize the evaluation runner
    print("Initializing evaluation runner...")
    runner = EvaluationRunner(
        db_session_factory=SessionLocal,
        eval_set_path="eval/evaluation_set_seed.json"
    )
    
    print(f"Loaded {len(runner.test_cases)} test cases")
    print()
    
    # Choose which model to evaluate
    print("Available models:")
    print("  1. gemini (Gemini 2.5 Flash)")
    print("  2. llama (Llama 3.2 3B via Ollama)")
    print("  3. gemma (Gemma 2 9B via Ollama)")
    print("  4. all (Run all models)")
    print()
    
    choice = input("Select model to evaluate (1-4) [default: 1]: ").strip() or "1"
    
    models_to_run = []
    if choice == "1":
        models_to_run = ["gemini"]
    elif choice == "2":
        models_to_run = ["llama"]
    elif choice == "3":
        models_to_run = ["gemma"]
    elif choice == "4":
        models_to_run = ["gemini", "llama", "gemma"]
    else:
        print(f"Invalid choice: {choice}. Using Gemini.")
        models_to_run = ["gemini"]
    
    print()
    print("=" * 80)
    
    # Run evaluation for each model
    all_results = {}
    
    for model in models_to_run:
        print()
        print(f"Running evaluation for model: {model.upper()}")
        print("-" * 80)
        
        try:
            results = await runner.run(
                model=model,
                ollama_base_url=settings.ollama_base_url,
                gemini_api_key=settings.gemini_api_key
            )
            
            all_results[model] = results
            
            # Print summary
            print()
            print(f"✅ Evaluation completed for {model.upper()}")
            print()
            print(f"📊 Summary Metrics:")
            print(f"   Faithfulness:      {results['faithfulness']:.2%}")
            print(f"   Answer Relevancy:  {results['answer_relevancy']:.2%}")
            print(f"   Refusal Accuracy:  {results['refusal_accuracy']:.2%}")
            print(f"   Test Cases Run:    {results['test_cases_run']}")
            print()
            
            # Print individual test case results
            print(f"📝 Individual Test Cases:")
            print()
            for i, result in enumerate(results['results'], 1):
                status = "✅" if result.get('refusal_correct', True) else "❌"
                
                print(f"{i}. {status} {result['question'][:60]}...")
                
                if result['refusal_flag']:
                    print(f"   → REFUSED (expected: {result['expected_refusal']})")
                else:
                    print(f"   → Faithfulness: {result['faithfulness']:.2f}")
                    print(f"   → Relevancy: {result['answer_relevancy']:.2f}")
                
                if 'error' in result:
                    print(f"   ⚠️  Error: {result['error']}")
                
                print()
        
        except Exception as e:
            print(f"❌ Evaluation failed for {model}: {e}")
            import traceback
            traceback.print_exc()
    
    # Print comparison if multiple models were run
    if len(all_results) > 1:
        print()
        print("=" * 80)
        print("📊 Model Comparison")
        print("=" * 80)
        print()
        print(f"{'Model':<15} {'Faithfulness':<15} {'Relevancy':<15} {'Refusal Acc':<15}")
        print("-" * 60)
        
        for model, results in all_results.items():
            print(
                f"{model.upper():<15} "
                f"{results['faithfulness']:<15.2%} "
                f"{results['answer_relevancy']:<15.2%} "
                f"{results['refusal_accuracy']:<15.2%}"
            )
    
    print()
    print("=" * 80)
    print("✅ Evaluation complete! Results saved to database.")
    print()
    print("To view historical results, you can query the evaluation_results")
    print("and evaluation_aggregates tables in PostgreSQL.")
    print("=" * 80)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n\n⚠️  Evaluation interrupted by user.")
        sys.exit(1)
    except Exception as e:
        print(f"\n\n❌ Fatal error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
