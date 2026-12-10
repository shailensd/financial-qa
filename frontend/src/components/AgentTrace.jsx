import { useState } from 'react';
import PropTypes from 'prop-types';
import { IconChevron, IconSpark } from './Icons';

function getVerdictBadge(verdict) {
  switch (verdict) {
    case 'approved': return 'badge badge-green';
    case 'repair_numerical': return 'badge badge-yellow';
    case 'repair_citation': return 'badge badge-orange';
    default: return 'badge badge-gray';
  }
}

function formatVerdict(verdict) {
  if (!verdict) return 'Unknown';
  return verdict.split('_').map((w) => w.charAt(0).toUpperCase() + w.slice(1)).join(' ');
}

function getRepairBadge(count) {
  if (count === 0) return 'badge badge-green';
  if (count === 1) return 'badge badge-yellow';
  return 'badge badge-red';
}

const TASK_LABELS = {
  planner: 'Planning the searches',
  calc: 'Calculations',
  answer: 'Writing the answer',
};

/** Steps in the order they run; anything unexpected goes last. */
function orderedModels(modelsUsed) {
  const order = Object.keys(TASK_LABELS);
  return Object.entries(modelsUsed).sort(
    ([a], [b]) => (order.indexOf(a) + 1 || 99) - (order.indexOf(b) + 1 || 99),
  );
}

/**
 * AgentTrace: which model handled each step, the plan, tool results and the fact check.
 * Standalone it is a collapsible panel; `inline` (inside an answer card) shows the body directly.
 */
const AgentTrace = ({ agentTrace = null, inline = false }) => {
  const [open, setOpen] = useState(false);

  if (!agentTrace) return null;

  const {
    plan = [],
    tool_results = [],
    critic_verdict = 'unknown',
    repair_count = 0,
    models_used = {},
  } = agentTrace;

  const body = (
    <div className="trace-body">
      {Object.keys(models_used).length > 0 && (
        <div>
          <div className="trace-section-title">Models used</div>
          <div className="trace-models">
            {orderedModels(models_used).map(([task, model]) => (
              <div key={task} className="trace-model-row">
                <span style={{ color: 'var(--text-2)' }}>{TASK_LABELS[task] || task}</span>
                <span className="trace-tool-name">{model}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="trace-stats">
        <div className="trace-stat">
          <div className="trace-section-title">Fact check</div>
          <span className={getVerdictBadge(critic_verdict)}>{formatVerdict(critic_verdict)}</span>
        </div>
        <div className="trace-stat">
          <div className="trace-section-title">Revisions</div>
          <span className={getRepairBadge(repair_count)}>{repair_count}</span>
        </div>
      </div>

      {plan.length > 0 && (
        <div>
          <div className="trace-section-title">Planner · {plan.length} step{plan.length !== 1 ? 's' : ''}</div>
          {plan.map((step, i) => (
            <div key={i} className="trace-step">
              <div className="trace-tool-name">{step.tool}</div>
              {step.inputs && Object.keys(step.inputs).length > 0 && (
                <pre className="trace-pre">{JSON.stringify(step.inputs, null, 2)}</pre>
              )}
            </div>
          ))}
        </div>
      )}

      {tool_results.length > 0 && (
        <div>
          <div className="trace-section-title">Tool Results · {tool_results.length}</div>
          {tool_results.map((r, i) => (
            <div key={i} className="trace-step" style={{ borderLeftColor: 'var(--pos-line)' }}>
              <div className="trace-tool-name">{r.tool}</div>
              {r.output && (
                <pre className="trace-pre">{typeof r.output === 'string' ? r.output : JSON.stringify(r.output, null, 2)}</pre>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );

  if (inline) return body;

  return (
    <div className="card" style={{ overflow: 'hidden' }}>
      <button type="button" className="agent-trace-header" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
        <span className="trace-title">
          <IconSpark size={14} />
          Agent trace
          <span className={getVerdictBadge(critic_verdict)}>{formatVerdict(critic_verdict)}</span>
          <span className={getRepairBadge(repair_count)}>{repair_count} {repair_count === 1 ? 'repair' : 'repairs'}</span>
        </span>
        <IconChevron size={14} className={`chevron${open ? ' open' : ''}`} />
      </button>
      {open && body}
    </div>
  );
};

AgentTrace.propTypes = {
  agentTrace: PropTypes.shape({
    plan: PropTypes.arrayOf(PropTypes.shape({
      tool: PropTypes.string.isRequired,
      inputs: PropTypes.object,
    })),
    tool_results: PropTypes.arrayOf(PropTypes.shape({
      tool: PropTypes.string.isRequired,
      output: PropTypes.oneOfType([PropTypes.string, PropTypes.object]),
    })),
    critic_verdict: PropTypes.string,
    repair_count: PropTypes.number,
    models_used: PropTypes.objectOf(PropTypes.string),
  }),
  inline: PropTypes.bool,
};

export default AgentTrace;
