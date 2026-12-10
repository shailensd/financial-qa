import { Component } from 'react';
import PropTypes from 'prop-types';
import { IconAlert } from './Icons';

/** Catches render errors so one broken panel doesn't blank the whole app. */
export default class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  componentDidCatch(error, info) {
    console.error('UI error:', error, info?.componentStack);
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="error-state" role="alert">
        <IconAlert size={22} />
        <div>
          <h2>Something went wrong{this.props.area ? ` in ${this.props.area}` : ''}</h2>
          <p>Try again. If it keeps happening, reload the page.</p>
        </div>
        <div style={{ display: 'flex', gap: 8 }}>
          <button type="button" className="btn btn-secondary" onClick={() => this.setState({ error: null })}>Try again</button>
          <button type="button" className="btn btn-ghost" onClick={() => window.location.reload()}>Reload</button>
        </div>
      </div>
    );
  }
}
ErrorBoundary.propTypes = { children: PropTypes.node, area: PropTypes.string };
