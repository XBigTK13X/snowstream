import AdminFormPage from '../admin-form-page'

import Snow from '@snowsuite/expo-snowui'

const kinds = [
    'HdHomeRun',
    'IptvM3u',
    'FrigateNvr',
    'TubeArchivist'
]

const isLiveSource = (form) => ['HdHomeRun', 'IptvM3u'].includes(form.kind)

export default function StreamSourceEditPage() {
    return (
        <AdminFormPage
            kind="Stream Source"
            fields={[
                { label: 'Name', key: 'name' },
                { label: 'Kind', key: 'kind', input: 'dropdown', options: kinds },
                { label: 'URL', key: 'url' },
                { label: 'Username', key: 'username' },
                { label: 'Password', key: 'password' },
                {
                    label: 'Slots',
                    key: 'slots',
                    visible: isLiveSource,
                    note: (form) => form.kind === 'HdHomeRun'
                        ? 'Leave blank to use the tuner count reported by the device when available.'
                        : 'Leave blank for no Snowstream limit.'
                }
            ]}
            loadExisting={(apiClient, routeParams) => {
                if (!routeParams?.streamSourceId) {
                    return new Promise(resolve => { resolve(null) })
                }
                return apiClient.getStreamSource(routeParams?.streamSourceId, true)
            }}
            saveItem={(apiClient, form) => {
                if (!isLiveSource(form)) {
                    const { slots, ...source } = form
                    return apiClient.saveStreamSource(source)
                }
                const text = String(form.slots ?? '').trim()
                const slots = text ? Number(text) : null
                if (text && (!/^\d+$/.test(text) || slots < 1 || slots > 2147483647)) {
                    throw new Error('Slots must be a whole number from 1 to 2147483647, or blank.')
                }
                return apiClient.saveStreamSource({ ...form, slots })
            }}
            deleteItem={(apiClient, form) => {
                return apiClient.deleteStreamSource(form.id)
            }}
            listRoute={(routes) => {
                return routes.adminStreamSourceList
            }}
            editButtons={(routes, currentRoute, navPush) => {
                return (
                    <Snow.TextButton
                        title="Streamables"
                        onPress={navPush({
                            path: routes.adminStreamablesEdit,
                            params: { streamSourceId: currentRoute.routeParams.streamSourceId }
                        })} />
                )
            }}
        />
    )
}
