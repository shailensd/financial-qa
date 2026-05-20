"""
LLM Router for FinDoc Intelligence.

This module provides a unified interface for calling multiple LLM models
through LiteLLM, with retry logic and sequential execution to avoid RAM pressure.
"""

from typing import List, Dict, Any, Optional
import litellm
from litellm import completion
from litellm.exceptions import Timeout, APIConnectionError


class LLMRouter:
    """
    Router for LLM model calls using LiteLLM.
    
    Provides a unified interface for calling:
    - Llama 3.3 70B via Groq
    - Llama 4 Scout via Groq
    - Gemini 2.5 Flash via Google AI Studio
    
    Models are called sequentially (never concurrently) to avoid RAM pressure.
    Implements retry logic for timeout exceptions.
    """
    
    # Model name mappings
    MODELS = {
        "llama": "groq/llama-3.3-70b-versatile",
        "gemma": "groq/meta-llama/llama-4-scout-17b-16e-instruct",
        "gemini": "gemini/gemini-2.5-flash"
    }
    
    def __init__(self, ollama_base_url: str = "http://localhost:11434", gemini_api_key: Optional[str] = None, groq_api_key: Optional[str] = None):
        """
        Initialize the LLM router.
        
        Args:
            ollama_base_url: Base URL for Ollama API (kept for backwards compatibility)
            gemini_api_key: API key for Google AI Studio (required for Gemini)
            groq_api_key: API key for Groq (required for Llama models)
        """
        self.ollama_base_url = ollama_base_url
        self.gemini_api_key = gemini_api_key
        self.groq_api_key = groq_api_key
        
        # Configure LiteLLM
        litellm.set_verbose = False
    
    def complete(self, model: str, messages: List[Dict[str, str]], **kwargs) -> str:
        """
        Call an LLM model with the given messages.
        
        Args:
            model: Model name ("llama", "gemma", or "gemini")
            messages: List of message dicts with "role" and "content" keys
            **kwargs: Additional arguments to pass to LiteLLM (temperature, max_tokens, etc.)
        
        Returns:
            The model's response text
        
        Raises:
            ValueError: If model name is not recognized
            Timeout: If the API call times out after retry
            APIConnectionError: If connection to the API fails after retry
        """
        # Map model name to LiteLLM model string
        if model not in self.MODELS:
            raise ValueError(
                f"Unknown model: {model}. Must be one of: {list(self.MODELS.keys())}"
            )
        
        litellm_model = self.MODELS[model]
        
        # Call with retry logic
        return self._retry_once(litellm_model, messages, **kwargs)
    
    def _retry_once(self, model: str, messages: List[Dict[str, str]], **kwargs) -> str:
        """
        Call LiteLLM with retry logic for rate limit, timeout, and connection exceptions.
        
        Attempts the call up to 4 times with exponential backoff.
        
        Args:
            model: LiteLLM model string (e.g., "ollama/llama3.2:3b")
            messages: List of message dicts
            **kwargs: Additional arguments for LiteLLM
        
        Returns:
            The model's response text
        
        Raises:
            Exception: If all attempts fail
        """
        import time
        from litellm.exceptions import Timeout, APIConnectionError, RateLimitError
        
        # Prepare kwargs for LiteLLM
        call_kwargs = {
            "model": model,
            "messages": messages,
            **kwargs
        }
        
        # Add API key for Gemini models
        if "gemini" in model and self.gemini_api_key:
            call_kwargs["api_key"] = self.gemini_api_key
        
        # Add API key for Groq models
        if "groq" in model and self.groq_api_key:
            call_kwargs["api_key"] = self.groq_api_key
        
        max_retries = 3
        base_delay = 2.0
        
        for attempt in range(max_retries + 1):
            try:
                response = completion(**call_kwargs)
                return response.choices[0].message.content
            except (Timeout, APIConnectionError, RateLimitError) as e:
                if attempt == max_retries:
                    # Re-raise the original exception after all retries fail
                    raise e
                
                # Calculate delay with exponential backoff
                delay = base_delay * (2 ** attempt)
                
                # Optional: parse exact wait time from Groq RateLimitError message if present
                if isinstance(e, RateLimitError):
                    try:
                        import re
                        msg = str(e)
                        match = re.search(r"try again in ([\d\.]+)s", msg)
                        if match:
                            delay = max(delay, float(match.group(1)) + 0.5)
                    except Exception:
                        pass
                
                import logging
                logger = logging.getLogger(__name__)
                logger.warning(f"LiteLLM call failed (attempt {attempt + 1}/{max_retries + 1}): {type(e).__name__} - {str(e)[:100]}. Retrying in {delay:.2f}s...")
                time.sleep(delay)
