import { Component } from '/js/preact.module.js';
import { html } from '/js/utils.js';
import { WebSocketState } from '/js/consts.js';

const statusLabels = {
    [WebSocketState.CONNECTED]: 'Connected',
    [WebSocketState.RECONNECTING]: 'Reconnecting',
    [WebSocketState.DISCONNECTED]: 'Disconnected',
};

export default class WebSocketStatusIndicator extends Component {
    constructor(props) {
        super(props);
        this.state = {
            status: WebSocketState.DISCONNECTED
        };

        this.statusHandlers = {
            ws_connected: () => this.setState({ status: WebSocketState.CONNECTED }),
            ws_reconnecting: () => this.setState({ status: WebSocketState.RECONNECTING }),
            ws_disconnected: () => this.setState({ status: WebSocketState.DISCONNECTED }),
        };
    }

    componentDidMount() {
        for (const [event, handler] of Object.entries(this.statusHandlers)) window.mitty.on(event, handler);
    }

    componentWillUnmount() {
        for (const [event, handler] of Object.entries(this.statusHandlers)) window.mitty.off(event, handler);
    }

    render({ onClick }, { status }) {
        const label = statusLabels[status];
        const state = label.toLowerCase();
        const action = status === WebSocketState.DISCONNECTED ? 'Server disconnected. Reconnect to JoyDance' : `Server ${state}`;
        return html`<button type="button" class="ws-status" data-status=${state}
            title=${label} aria-label=${action} onClick=${onClick}></button>`;
    }
}
