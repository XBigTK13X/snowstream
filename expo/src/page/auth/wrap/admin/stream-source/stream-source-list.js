import AdminListPage from '../admin-list-page'

const loadSources = async (apiClient) => {
    const [sources, usage] = await Promise.all([
        apiClient.getStreamSourceList(),
        apiClient.getStreamSourceUsage()
    ])
    const bySource = new Map(usage?.map((item) => [item.stream_source_id, item]))
    return sources?.map((source) => ({ ...source, usage: bySource.get(source.id) }))
}

const sourceUsage = (source) => {
    if (!['HdHomeRun', 'IptvM3u'].includes(source.kind)) {
        return null
    }
    const usage = source.usage
    if (!usage || usage.capacity_pending) {
        return 'Slot usage unknown'
    }
    const count = usage.active_channel_count
    const capacity = usage.effective_capacity
    const slots = count === 1 ? 'slot' : 'slots'
    return capacity == null
        ? `${count} ${slots} in use · no configured limit`
        : `${count} of ${capacity} slots in use`
}

export default function StreamSourceListPage() {
    return (
        <AdminListPage
            kind="stream source"
            editPath={(routes) => routes.adminStreamSourceEdit}
            editParams={(item) => ({ streamSourceId: item.id })}
            loadItems={loadSources}
            itemDetail={sourceUsage}
            refreshInterval={5000}
        />
    )
}
