import { Component } from '/js/preact.module.js';
import { html } from '/js/utils.js';
import { PairingMethod, WsCommand, formatPairingCode, isPrivateIPv4, pairingAddressField, usesPairingCode } from '/js/consts.js';
import PairingMethodPicker from '/js/components/PairingMethodPicker.js';
import IpAddressField from '/js/components/IpAddressField.js';
import PairingCodeField from '/js/components/PairingCodeField.js';
import ActionIcon from '/js/components/ActionIcon.js';

const methodNames = {default:'JD 20-22', fast:'Fast', stadia:'Stadia', old:'JD 16-19', jdmo:'JDMO 2021', jd23:'JD23+', jdnow:'JD Now'};
const connectionKey = connection => usesPairingCode(connection.pairing_method) ? (connection.pairing_method === PairingMethod.JDNOW ? 'jdnow:' : 'code:') + connection.pairing_code :
    connection.console_url || `${connection.pairing_method === PairingMethod.OLD ? 'ws' : 'wss'}://${connection.console_ip_addr}:8080/smartphone`;
const connectionKeys = connection => connection.console_urls || [connectionKey(connection)];
const selectionKey = connection => connection.id || 'local:' + (connection.title_id || '') + ':' + connectionKey(connection);

function connectionDetails(connection) {
    const { pairing_method, pairing_code } = connection
    const address = connection[pairingAddressField(pairing_method)]
    return html`
        <span>${methodNames[pairing_method]}${address && ` · ${address}`}</span>
        ${usesPairingCode(pairing_method) && pairing_code && html`
            <span class="connection-code">
                <span aria-hidden="true">·</span> <span class="connection-code-digits">${formatPairingCode(pairing_code, pairing_method)}</span>
            </span>
        `}
    `
}

export default class Connections extends Component {
    constructor(props) {
        super(props)
        this.state = { saved: window.CONNECTIONS || [], local: [], pickerOpen: null, draft: null, scanning: false, saving: false, error: '', scanMessage: '', scanError: '' }
        this.scan = this.scan.bind(this)
        this.save = this.save.bind(this)
        this.closeEditor = this.closeEditor.bind(this)
        this.onSavedConnections = this.onSavedConnections.bind(this)
    }

    componentDidMount() {
        window.mitty.on('resp_' + WsCommand.GET_CONNECTIONS, this.onSavedConnections)
        const previous = this.state.saved.find(connection => Object.keys(this.props.config).every(key => connection[key] === this.props.config[key]))
        if (previous || this.state.saved.length) this.props.onSelect(previous || this.state.saved[0])
    }

    componentWillUnmount() {
        window.mitty.off('resp_' + WsCommand.GET_CONNECTIONS, this.onSavedConnections)
        this.scanRequest?.abort()
        this.saveRequest?.abort()
    }

    onSavedConnections(saved) {
        // A shared list update must not change the settings selected in this tab.
        this.setState({ saved })
    }

    newDraft(connection = {}) {
        if (this.state.saving) return
        this.setState({ draft: {
            ...this.props.config, name: '', ...connection,
            host_ip_addr: isPrivateIPv4(window.location.hostname) ? window.location.hostname : (connection.host_ip_addr || this.props.config.host_ip_addr),
        }, error: '' }, () => {
            this.editorDialog.showModal()
            document.getElementById('connectionName').focus()
        })
    }

    closeEditor() {
        if (this.state.saving) return
        this.editorDialog.close()
        this.setState({draft:null, error:''})
        if (document.activeElement === document.body) this.pickerButton?.focus()
    }

    changeDraft(key, value) {
        this.setState(state => {
            const draft = {...state.draft, [key]: value}
            if (value !== state.draft[key] && ['pairing_method', 'console_ip_addr'].includes(key)) delete draft.console_url
            return { draft }
        })
    }

    async save(event) {
        event.preventDefault()
        if (this.state.saving) return
        this.setState({ saving: true, error: '' })
        this.saveRequest = new AbortController()
        try {
            const response = await fetch('/connections', {
                method: 'POST', headers: {'Content-Type':'application/json'},
                body: JSON.stringify(this.state.draft), signal: this.saveRequest.signal,
            })
            const data = await response.json()
            if (!response.ok) throw new Error(data.error || 'Could not save this connection.')
            this.onSavedConnections(data.connections)
            this.props.onSelect(data.connection)
            // Re-enable the opener before the dialog restores focus.
            this.setState({ saving: false }, this.closeEditor)
        } catch (error) {
            if (error.name !== 'AbortError') this.setState({ error: error.message })
        } finally {
            this.setState({ saving: false })
        }
    }

    async remove(connection) {
        if (this.state.saving) return
        if (!window.confirm(`Are you sure you want to delete the saved connection "${connection.name}"?`)) return
        this.setState({ error: '' })
        try {
            const response = await fetch('/connections/' + encodeURIComponent(connection.id), {method:'DELETE'})
            const data = await response.json()
            if (!response.ok) throw new Error(data.error || 'Could not delete this connection.')
            this.onSavedConnections(data.connections)
            if (this.props.selected?.id === connection.id) {
                this.props.onSelect(null)
                this.setState({pickerOpen: true})
            }
            if (this.state.draft?.id === connection.id) this.setState({draft:null})
        } catch (error) {
            this.setState({ error: error.message })
        }
    }

    async scan(event) {
        if (this.state.scanning) return
        const restoreFocus = event.currentTarget === document.activeElement
        this.setState({ scanning: true, pickerOpen: true, local: [], error: '', scanError: '', scanMessage: 'Looking for games on the same network…' })
        this.scanRequest = new AbortController()
        try {
            const response = await fetch('/discovery', {signal:this.scanRequest.signal, cache:'no-store'})
            const data = await response.json()
            if (!response.ok) throw new Error(data.error || 'Could not scan the network.')
            const method = this.props.selected?.pairing_method || this.props.config.pairing_method
            const local = data.consoles.map(console => ({
                ...this.props.config, name: console.name.slice(0, 80),
                pairing_method: console.protocol === 'v1' ? PairingMethod.OLD :
                    (method === PairingMethod.JDMO ? PairingMethod.JDMO : PairingMethod.DEFAULT),
                console_ip_addr: console.console_ip_addr || '', pairing_code: console.pairing_code || '',
                ...(console.console_url ? {console_url:console.console_url} : {}),
                ...(console.console_urls ? {console_urls:console.console_urls} : {}),
                ...(console.title_id ? {title_id:console.title_id} : {}),
            }))
            this.setState({ local, scanMessage: local.length ? 'Local games found. Select one, or save it for later.' :
                'No local games found. Open the game’s phone pairing screen, or add a connection manually.' })
        } catch (error) {
            if (error.name !== 'AbortError') this.setState({ scanMessage: '', scanError: error.message })
        } finally {
            this.setState({ scanning: false }, () => {
                if (restoreFocus && document.activeElement === document.body) {
                    (this.scanButton || this.setupScanButton)?.focus()
                }
            })
        }
    }

    renderPickerActions(showLabels = false) {
        const { scanning, saving } = this.state
        const scanLabel = scanning ? 'Scanning…' : 'Scan network'
        const addLabel = showLabels ? 'Add manually' : 'Add connection'
        const buttonClass = showLabels ? 'pure-button' : 'pure-button icon-button'
        const scanButtonRef = showLabels ? element => this.setupScanButton = element : element => this.scanButton = element
        return html`
            <div class="connection-actions">
                <button type="button" class=${buttonClass} disabled=${scanning} aria-busy=${scanning}
                    aria-label=${scanLabel} title=${scanLabel} ref=${scanButtonRef} onClick=${this.scan}>
                    <${ActionIcon} name=${scanning ? 'loading' : 'scan'} />${showLabels && scanLabel}
                </button>
                <button type="button" class=${buttonClass + ' pure-button-primary'} disabled=${saving}
                    aria-label=${addLabel} title=${addLabel} onClick=${() => this.newDraft()}>
                    <${ActionIcon} name="add" />${showLabels && addLabel}
                </button>
            </div>
        `
    }

    renderConnectionAction(connection, summary = false) {
        const label = connection.id ? 'Edit' : 'Save'
        return html`
            <button type="button" class=${connection.id ? 'pure-button icon-button' : 'pure-button'}
                disabled=${this.state.saving}
                aria-label=${summary ? `${label} selected connection` : `${label} ${connection.name}`}
                title=${`${label} connection`} onClick=${() => this.newDraft(connection)}>
                ${connection.id ? html`<${ActionIcon} name="edit" />` : 'Save'}
            </button>
        `
    }

    renderConnectionList(label, connections, localKeys) {
        if (!connections.length) return null
        return html`
            <ul class="connections-list" aria-label=${label}>
                ${connections.map(connection => {
                    const key = selectionKey(connection)
                    const selected = this.props.selected && selectionKey(this.props.selected) === key
                    return html`
                        <li key=${key} class=${selected ? 'selected' : ''}>
                            <button type="button" class="connection-choice" aria-current=${selected ? 'true' : undefined}
                                disabled=${this.state.saving} onClick=${() => {
                                    this.props.onSelect(connection)
                                    this.setState({pickerOpen: false, scanMessage: ''}, () => this.pickerButton?.focus())
                                }}>
                                <span>
                                    <strong>${connection.name}</strong>
                                    ${connection.id && localKeys.has(connectionKey(connection)) && html`
                                        <span class="connection-source">Found on network</span>
                                    `}
                                    <small class="connection-details">${connectionDetails(connection)}</small>
                                </span>
                            </button>
                            <div class="connection-actions">
                                ${this.renderConnectionAction(connection)}
                                ${connection.id && html`
                                    <button type="button" class="pure-button pure-button-error icon-button" disabled=${this.state.saving}
                                        aria-label=${'Delete ' + connection.name} title="Delete connection"
                                        onClick=${() => this.remove(connection)}><${ActionIcon} name="delete" /></button>
                                `}
                            </div>
                        </li>
                    `
                })}
            </ul>
        `
    }

    render(props, state) {
        const selected = props.selected
        const selectedSaved = selected?.id && state.saved.find(connection => connection.id === selected.id)
        const savedKeys = new Set(state.saved.map(connectionKey))
        const localKeys = new Set(state.local.flatMap(connectionKeys))
        const selectedSource = selectedSaved ? (localKeys.has(connectionKey(selected)) ? 'Local' : '') : selected?.id ? 'Unsaved' : 'Local'
        const unsaved = state.local.filter(connection => connection === selected || !connectionKeys(connection).some(key => savedKeys.has(key)))
        const hasConnections = state.saved.length > 0 || unsaved.length > 0
        const showSetup = !selected && !hasConnections
        const hasFoundGroup = Boolean(unsaved.length || state.scanMessage || state.scanError)
        const groupTitle = state.saved.length ? 'Saved' : hasFoundGroup ? 'Found on network' : ''
        const pickerOpen = state.pickerOpen ?? !selected
        const draft = state.draft
        const foundGroup = hasFoundGroup && html`
            <section class="connection-found" aria-label="Found on network">
                ${(state.saved.length > 0 || showSetup) && html`<h3 class="connection-group-title">Found on network</h3>`}
                <p class="connection-status" role="status">${state.scanMessage}</p>
                ${state.scanError && html`<p class="connection-error" role="alert">${state.scanError}</p>`}
                ${this.renderConnectionList('Found on network', unsaved, localKeys)}
                ${unsaved.some(connection => usesPairingCode(connection.pairing_method)) && html`
                    <p>For JDMO 2021, use Save to choose its pairing method before connecting.</p>
                `}
            </section>
        `
        return html`
            <section class="connections" aria-label="Connections">
                <div class="connections-heading">
                    <h2>Connections</h2>
                </div>
                ${showSetup ? html`
                    <div class="connection-setup">
                        <div class="connection-setup-copy">
                            <h3>Set up your first connection</h3>
                            <p>Find a game on your network or add one manually.</p>
                        </div>
                        ${this.renderPickerActions(true)}
                    </div>
                    ${foundGroup}
                ` : html`
                    <div class="connection-summary">
                        <button type="button" class="connection-toggle" aria-controls="connection-picker" aria-expanded=${pickerOpen}
                            disabled=${state.saving} ref=${element => this.pickerButton = element}
                            onClick=${() => this.setState({pickerOpen: !pickerOpen})}>
                            <span class="connection-summary-info">
                                <strong>${selected?.name || 'Choose a connection'}</strong>
                                ${selected && html`
                                    ${selectedSource && html`<span class="connection-source">${selectedSource}</span>`}
                                    <span class="connection-details">${connectionDetails(selected)}</span>
                                `}
                            </span>
                            <${ActionIcon} name="caret-down" />
                        </button>
                        ${selected && this.renderConnectionAction(selectedSaved || {...selected, id: undefined}, true)}
                    </div>
                `}
                ${state.error && !draft && html`<p class="connection-error" role="alert">${state.error}</p>`}
                <div id="connection-picker" class="connection-picker" hidden=${!pickerOpen || showSetup}>
                    ${!showSetup && html`
                        <div class="connection-picker-toolbar">
                            ${groupTitle && html`<h3 class="connection-group-title">${groupTitle}</h3>`}
                            ${this.renderPickerActions()}
                        </div>
                        <div class="connection-picker-list">
                            ${!hasConnections && !hasFoundGroup && html`<p>No other connections. Add one or scan your local network.</p>`}
                            ${this.renderConnectionList('Saved', state.saved, localKeys)}
                            ${foundGroup}
                        </div>
                    `}
                </div>
                ${draft && html`
                    <dialog class="connection-dialog" aria-labelledby="connection-editor-title"
                        ref=${element => this.editorDialog = element}
                        onCancel=${event => { event.preventDefault(); this.closeEditor() }}>
                        <div class="connection-dialog-heading">
                            <h3 id="connection-editor-title">${draft.id ? 'Edit connection' : 'Add connection'}</h3>
                            <button type="button" class="pure-button icon-button" disabled=${state.saving}
                                aria-label="Close connection editor" title="Close" onClick=${this.closeEditor}>
                                <${ActionIcon} name="close" />
                            </button>
                        </div>
                        <form class="pure-form pure-form-stacked connection-editor" onSubmit=${this.save}>
                            <fieldset disabled=${state.saving}>
                                <div class="pure-g">
                                    <div class="pure-u-1">
                                        <label for="connectionName">Name</label>
                                        <input required id="connectionName" maxlength="80" value=${draft.name} placeholder="e.g. Living room" onChange=${event => this.changeDraft('name', event.target.value)} />
                                    </div>
                                    <div class="pure-u-1"><${PairingMethodPicker} pairing_method=${draft.pairing_method} onChange=${value => this.changeDraft('pairing_method', value)} /></div>
                                    ${pairingAddressField(draft.pairing_method) && html`
                                        <div class="pure-u-1-2"><${IpAddressField} ...${draft} onChange=${value => this.changeDraft(pairingAddressField(draft.pairing_method), value)} /></div>
                                    `}
                                    <div class=${pairingAddressField(draft.pairing_method) ? 'pure-u-1-2' : 'pure-u-1'}>
                                        <${PairingCodeField} ...${draft} onChange=${value => this.changeDraft('pairing_code', value)} />
                                    </div>
                                </div>
                                ${state.error && html`<p class="connection-error" role="alert">${state.error}</p>`}
                                <div class="connection-actions">
                                    <button type="submit" class="pure-button pure-button-primary">${state.saving ? 'Saving…' : draft.id ? 'Save changes' : 'Add connection'}</button>
                                </div>
                            </fieldset>
                        </form>
                    </dialog>
                `}
            </section>
        `
    }
}
