"""
Simple evaluation runner - runs Gemini evaluation without prompts.

Usage:
    python run_evaluation_simple.py [model]
    
Examples:
    python run_evaluation_simple.py           # Runs Gemini (default)
    python run_evaluation_simple.py llama     # Runs Llama
    python run_evaluation_simple.py gemma     # Runs Gemma
"""

import asyncio
import sys
from pathlib import Path

# Add the backend directory to the path
sys.path.insert(0, str(Path(__file__).parent))

from eval.runner import EvaluationRunner
from app.database import SessionLocal
from app.config import settings


async def main():
    # Get model from command line argument, default to gemini
    model = sys.argv[1] if len(sys.argv) > 1 else "gemini"
    
    if model not in ["gemini", "llama", "gemma"]:
        print(f"Error: Invalid model '{model}'. Must be one of: gemini, llama, gemma")
        sys.exit(1)
    
    print(f"Running evaluation for {model.upper()}...")
    print()
    
    # Initialize runner
    runner = EvaluationRunner(
        db_session_factory=SessionLocal,
        eval_set_path="eval/evaluation_set_seed.json"
    )
    
    # Run evaluation
    results = await runner.run(
        model=model,
        ollama_base_url=settings.ollama_base_url,
        gemini_api_key=settings.gemini_api_key
    )
    
    # Print results
    print(f"=== Evaluation Results for {model.upper()} ===")
    print(f"Faithfulness:      {results['faithfulness']:.2%}")
    print(f"Answer Relevancy:  {results['answer_relevancy']:.2%}")
    print(f"Refusal Accuracy:  {results['refusal_accuracy']:.2%}")
    print(f"Test Cases Run:    {results['test_cases_run']}")
    print()
    print("Results saved to database.")


if __name__ == "__main__":
    asyncio.run(main())
