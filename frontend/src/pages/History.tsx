import React, { useState, useEffect } from 'react';
import {
  Card,
  Table,
  Tag,
  Select,
  Input,
  Space,
  Button,
  DatePicker,
  Descriptions,
  Modal,
  message,
} from 'antd';
import { SearchOutlined, ReloadOutlined, EyeOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import dayjs from 'dayjs';
import { api } from '../services/api';
import type { CheckHistory } from '../types';
import { CategoryMap } from '../types';

const { RangePicker } = DatePicker;

const ALERT_LEVEL_MAP = {
  critical: { label: '已过期', color: 'red', emoji: '🔴' },
  urgent: { label: '紧急', color: 'orange', emoji: '🟠' },
  warning: { label: '警告', color: 'gold', emoji: '🟡' },
  notice: { label: '注意', color: 'blue', emoji: '🔵' },
  ok: { label: '正常', color: 'green', emoji: '✅' },
};

function History(): React.ReactElement {
  const [loading, setLoading] = useState(false);
  const [data, setData] = useState<CheckHistory[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [filterName, setFilterName] = useState('');
  const [filterCategory, setFilterCategory] = useState<string>('all');
  const [filterLevel, setFilterLevel] = useState<string>('all');
  const [dateRange, setDateRange] = useState<[dayjs.Dayjs | null, dayjs.Dayjs | null] | null>(null);
  const [detailVisible, setDetailVisible] = useState(false);
  const [selectedRecord, setSelectedRecord] = useState<CheckHistory | null>(null);

  const fetchData = async () => {
    setLoading(true);
    try {
      const response = await api.getHistory({
        limit: pageSize,
        offset: (page - 1) * pageSize,
        name: filterName || undefined,
        category: filterCategory !== 'all' ? filterCategory : undefined,
        level: filterLevel !== 'all' ? filterLevel : undefined,
      });
      setData(response.items);
      setTotal(response.total);
    } catch (error) {
      message.error(`获取数据失败: ${error instanceof Error ? error.message : '未知错误'}`);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, [page, pageSize]);

  const handleSearch = () => {
    setPage(1);
    fetchData();
  };

  const handleReset = () => {
    setFilterName('');
    setFilterCategory('all');
    setFilterLevel('all');
    setDateRange(null);
    setPage(1);
    fetchData();
  };

  const showDetail = (record: CheckHistory) => {
    setSelectedRecord(record);
    setDetailVisible(true);
  };

  const columns: ColumnsType<CheckHistory> = [
    {
      title: '检测时间',
      dataIndex: 'check_time',
      key: 'check_time',
      width: 180,
      render: (time: string) => dayjs(time).format('YYYY-MM-DD HH:mm:ss'),
      sorter: (a, b) => dayjs(a.check_time).unix() - dayjs(b.check_time).unix(),
    },
    {
      title: '状态',
      dataIndex: 'level',
      key: 'level',
      width: 100,
      render: (level: string) => {
        const info = ALERT_LEVEL_MAP[level as keyof typeof ALERT_LEVEL_MAP];
        return (
          <Tag color={info?.color}>
            {info?.emoji} {info?.label}
          </Tag>
        );
      },
      filters: [
        { text: '🔴 已过期', value: 'critical' },
        { text: '🟠 紧急', value: 'urgent' },
        { text: '🟡 警告', value: 'warning' },
        { text: '🔵 注意', value: 'notice' },
        { text: '✅ 正常', value: 'ok' },
      ],
      onFilter: (value, record) => record.level === value,
    },
    {
      title: '分类',
      dataIndex: 'category',
      key: 'category',
      width: 120,
      render: (category: string) => (
        <Tag>
          {CategoryMap[category as keyof typeof CategoryMap]?.icon}{' '}
          {CategoryMap[category as keyof typeof CategoryMap]?.label}
        </Tag>
      ),
    },
    {
      title: '名称',
      dataIndex: 'name',
      key: 'name',
      width: 180,
      ellipsis: true,
    },
    {
      title: '目标',
      dataIndex: 'target',
      key: 'target',
      ellipsis: true,
    },
    {
      title: '到期日期',
      dataIndex: 'expire_at',
      key: 'expire_at',
      width: 140,
      render: (date: string | null) => (date ? dayjs(date).format('YYYY-MM-DD HH:mm') : '-'),
    },
    {
      title: '剩余天数',
      dataIndex: 'days_remaining',
      key: 'days_remaining',
      width: 100,
      align: 'right',
      render: (days: number | null, record) => {
        if (record.error) {
          return <Tag color="red">检测失败</Tag>;
        }
        if (days === null) return '-';
        if (days <= 0) {
          return (
            <span style={{ color: '#cf1322', fontWeight: 'bold' }}>
              已过期 {Math.abs(days)} 天
            </span>
          );
        }
        return <span>{days} 天</span>;
      },
    },
    {
      title: '操作',
      key: 'action',
      width: 100,
      fixed: 'right' as const,
      render: (_, record) => (
        <Button type="link" size="small" icon={<EyeOutlined />} onClick={() => showDetail(record)}>
          详情
        </Button>
      ),
    },
  ];

  return (
    <div>
      <Card>
        <Space wrap size="middle">
          <Input
            placeholder="搜索名称"
            value={filterName}
            onChange={(e) => setFilterName(e.target.value)}
            style={{ width: 200 }}
            prefix={<SearchOutlined />}
          />
          <Select
            placeholder="选择分类"
            value={filterCategory}
            onChange={setFilterCategory}
            style={{ width: 150 }}
            options={[
              { value: 'all', label: '全部分类' },
              { value: 'tls', label: '🌐 TLS/HTTPS' },
              { value: 'k8s', label: '☸️ Kubernetes' },
              { value: 'domain', label: '🏷️ 域名' },
            ]}
          />
          <Select
            placeholder="选择状态"
            value={filterLevel}
            onChange={setFilterLevel}
            style={{ width: 150 }}
            options={[
              { value: 'all', label: '全部状态' },
              { value: 'critical', label: '🔴 已过期' },
              { value: 'urgent', label: '🟠 紧急' },
              { value: 'warning', label: '🟡 警告' },
              { value: 'notice', label: '🔵 注意' },
              { value: 'ok', label: '✅ 正常' },
            ]}
          />
          <RangePicker
            value={dateRange}
            onChange={(dates) => setDateRange(dates as [dayjs.Dayjs | null, dayjs.Dayjs | null] | null)}
            style={{ width: 300 }}
          />
          <Button type="primary" icon={<SearchOutlined />} onClick={handleSearch} loading={loading}>
            搜索
          </Button>
          <Button icon={<ReloadOutlined />} onClick={handleReset}>
            重置
          </Button>
        </Space>
      </Card>

      <Card title={`历史记录 (共 ${total} 条)`} style={{ marginTop: 16 }}>
        <Table
          columns={columns}
          dataSource={data}
          rowKey="id"
          loading={loading}
          pagination={{
            current: page,
            pageSize,
            total,
            showSizeChanger: true,
            showQuickJumper: true,
            showTotal: (t) => `共 ${t} 条`,
            onChange: (p, ps) => {
              setPage(p);
              setPageSize(ps);
            },
          }}
          scroll={{ x: 1200 }}
        />
      </Card>

      <Modal
        title="历史记录详情"
        open={detailVisible}
        onCancel={() => setDetailVisible(false)}
        footer={[
          <Button key="close" onClick={() => setDetailVisible(false)}>
            关闭
          </Button>,
        ]}
        width={700}
      >
        {selectedRecord && (
          <Descriptions bordered column={2}>
            <Descriptions.Item label="检测时间" span={2}>
              {dayjs(selectedRecord.check_time).format('YYYY-MM-DD HH:mm:ss')}
            </Descriptions.Item>
            <Descriptions.Item label="状态">
              <Tag
                color={
                  ALERT_LEVEL_MAP[selectedRecord.level as keyof typeof ALERT_LEVEL_MAP]?.color
                }
              >
                {ALERT_LEVEL_MAP[selectedRecord.level as keyof typeof ALERT_LEVEL_MAP]?.emoji}{' '}
                {ALERT_LEVEL_MAP[selectedRecord.level as keyof typeof ALERT_LEVEL_MAP]?.label}
              </Tag>
            </Descriptions.Item>
            <Descriptions.Item label="分类">
              <Tag>
                {CategoryMap[selectedRecord.category as keyof typeof CategoryMap]?.icon}{' '}
                {CategoryMap[selectedRecord.category as keyof typeof CategoryMap]?.label}
              </Tag>
            </Descriptions.Item>
            <Descriptions.Item label="名称" span={2}>
              {selectedRecord.name}
            </Descriptions.Item>
            <Descriptions.Item label="目标" span={2}>
              {selectedRecord.target}
            </Descriptions.Item>
            <Descriptions.Item label="到期日期">
              {selectedRecord.expire_at
                ? dayjs(selectedRecord.expire_at).format('YYYY-MM-DD HH:mm:ss')
                : '-'}
            </Descriptions.Item>
            <Descriptions.Item label="剩余天数">
              {selectedRecord.days_remaining !== null
                ? selectedRecord.days_remaining <= 0
                  ? `已过期 ${Math.abs(selectedRecord.days_remaining)} 天`
                  : `${selectedRecord.days_remaining} 天`
                : '-'}
            </Descriptions.Item>
            {selectedRecord.error && (
              <Descriptions.Item label="错误信息" span={2}>
                <span style={{ color: '#cf1322' }}>{selectedRecord.error}</span>
              </Descriptions.Item>
            )}
            {selectedRecord.extra && (
              <Descriptions.Item label="附加信息" span={2}>
                <pre
                  style={{
                    background: '#f5f5f5',
                    padding: 12,
                    borderRadius: 4,
                    maxHeight: 200,
                    overflow: 'auto',
                  }}
                >
                  {typeof selectedRecord.extra === 'string'
                    ? selectedRecord.extra
                    : JSON.stringify(selectedRecord.extra, null, 2)}
                </pre>
              </Descriptions.Item>
            )}
          </Descriptions>
        )}
      </Modal>
    </div>
  );
}

export default History;
