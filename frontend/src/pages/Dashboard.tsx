import React, { useState, useEffect, useCallback } from 'react';
import {
  Card,
  Row,
  Col,
  Statistic,
  Table,
  Tag,
  Button,
  Space,
  Select,
  message,
  Modal,
  Descriptions,
  Badge,
  Divider,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import {
  ReloadOutlined,
  CheckCircleOutlined,
  ExclamationCircleOutlined,
  WarningOutlined,
  InfoCircleOutlined,
  BellOutlined,
  SyncOutlined,
} from '@ant-design/icons';
import {
  PieChart,
  Pie,
  Cell,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
} from 'recharts';
import dayjs from 'dayjs';
import { api } from '../services/api';
import type { CheckResult, AlertLevelMap } from '../types';
import { CategoryMap } from '../types';

const { confirm } = Modal;

const ALERT_LEVEL_MAP: typeof AlertLevelMap = {
  critical: { label: '已过期', color: '#cf1322', emoji: '🔴' },
  urgent: { label: '紧急', color: '#d46b08', emoji: '🟠' },
  warning: { label: '警告', color: '#d4b106', emoji: '🟡' },
  notice: { label: '注意', color: '#096dd9', emoji: '🔵' },
  ok: { label: '正常', color: '#389e0d', emoji: '✅' },
};

const PIE_COLORS = ['#cf1322', '#d46b08', '#d4b106', '#096dd9', '#389e0d'];

function Dashboard(): React.ReactElement {
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [results, setResults] = useState<CheckResult[]>([]);
  const [summary, setSummary] = useState<{
    by_level: Record<string, number>;
    by_category: Record<string, number>;
    total: number;
    abnormal: number;
  } | null>(null);
  const [filterCategory, setFilterCategory] = useState<string>('all');
  const [filterLevel, setFilterLevel] = useState<string>('all');
  const [detailVisible, setDetailVisible] = useState(false);
  const [selectedResult, setSelectedResult] = useState<CheckResult | null>(null);

  const fetchData = useCallback(async () => {
    setLoading(true);
    try {
      const response = await api.getStatus();
      setResults(response.results);
      setSummary(response.summary);
    } catch (error) {
      message.error(`获取数据失败: ${error instanceof Error ? error.message : '未知错误'}`);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
    const interval = setInterval(fetchData, 60000);
    return () => clearInterval(interval);
  }, [fetchData]);

  const handleRefresh = async () => {
    setRefreshing(true);
    try {
      const response = await api.refresh();
      if (response.is_checking) {
        message.warning('当前正在检测中，请稍后重试');
      } else {
        setResults(response.results);
        setSummary(response.summary);
        message.success('刷新成功');
      }
    } catch (error) {
      const errMsg = error instanceof Error ? error.message : '未知错误';
      if (errMsg.includes('429') || errMsg.includes('正在检测')) {
        message.warning('当前正在检测中，请稍后重试');
      } else {
        message.error(`刷新失败: ${errMsg}`);
      }
    } finally {
      setRefreshing(false);
    }
  };

  const handleCheckNow = (pushFeishu: boolean) => {
    confirm({
      title: pushFeishu ? '检测并推送' : '立即检测',
      content: pushFeishu ? '确定要立即执行检测并推送飞书告警吗？' : '确定要立即执行检测吗？',
      icon: <WarningOutlined />,
      okText: '确认',
      cancelText: '取消',
      onOk: async () => {
        setLoading(true);
        try {
          const response = await api.triggerCheck(pushFeishu);
          setResults(response.results);
          setSummary(response.summary);
          message.success(pushFeishu ? '检测完成，已推送飞书' : '检测完成');
        } catch (error) {
          const errMsg = error instanceof Error ? error.message : '未知错误';
          if (errMsg.includes('429') || errMsg.includes('正在检测')) {
            message.warning('当前正在检测中，请稍后重试');
          } else {
            message.error(`操作失败: ${errMsg}`);
          }
        } finally {
          setLoading(false);
        }
      },
    });
  };

  const showDetail = (record: CheckResult) => {
    setSelectedResult(record);
    setDetailVisible(true);
  };

  const filteredResults = results.filter((r) => {
    const matchCategory = filterCategory === 'all' || r.category === filterCategory;
    const matchLevel = filterLevel === 'all' || r.level === filterLevel;
    return matchCategory && matchLevel;
  });

  const pieData = summary?.by_level
    ? Object.entries(summary.by_level).map(([level, count]) => ({
        name: ALERT_LEVEL_MAP[level as keyof typeof ALERT_LEVEL_MAP]?.label || level,
        value: count,
        level,
      }))
    : [];

  const barData = summary?.by_category
    ? Object.entries(summary.by_category).map(([category, count]) => ({
        name: CategoryMap[category as keyof typeof CategoryMap]?.label || category,
        count,
      }))
    : [];

  const columns: ColumnsType<CheckResult> = [
    {
      title: '状态',
      dataIndex: 'level',
      key: 'level',
      width: 100,
      render: (level: string) => {
        const info = ALERT_LEVEL_MAP[level as keyof typeof ALERT_LEVEL_MAP];
        return (
          <Tag color={info?.color} style={{ fontSize: 14, padding: '4px 12px' }}>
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
      render: (text: string, record: CheckResult) => (
        <a onClick={() => showDetail(record)}>{text}</a>
      ),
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
      render: (date: string | null) =>
        date ? dayjs(date).format('YYYY-MM-DD HH:mm') : '-',
    },
    {
      title: '剩余天数',
      dataIndex: 'days_remaining',
      key: 'days_remaining',
      width: 120,
      align: 'right',
      render: (days: number | null, record: CheckResult) => {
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
        return <span style={{ fontWeight: 500 }}>{days} 天</span>;
      },
      sorter: (a: CheckResult, b: CheckResult) => {
        const aDays = a.days_remaining ?? 999999;
        const bDays = b.days_remaining ?? 999999;
        return aDays - bDays;
      },
    },
    {
      title: '操作',
      key: 'action',
      width: 100,
      render: (_: unknown, record: CheckResult) => (
        <Button type="link" size="small" onClick={() => showDetail(record)}>
          详情
        </Button>
      ),
    },
  ];

  return (
    <div>
      <Row gutter={[16, 16]}>
        <Col span={24}>
          <Card>
            <Space wrap>
              <Button
                type="primary"
                icon={<SyncOutlined spin={refreshing} />}
                onClick={handleRefresh}
                loading={refreshing}
              >
                立即刷新
              </Button>
              <Button
                icon={<ReloadOutlined />}
                onClick={() => handleCheckNow(false)}
                loading={loading}
              >
                立即检测
              </Button>
              <Button
                icon={<BellOutlined />}
                onClick={() => handleCheckNow(true)}
                loading={loading}
              >
                检测并推送
              </Button>
              <Button icon={<ReloadOutlined />} onClick={fetchData} loading={loading}>
                刷新数据
              </Button>
              <Select
                style={{ width: 150 }}
                value={filterCategory}
                onChange={setFilterCategory}
                options={[
                  { value: 'all', label: '全部分类' },
                  { value: 'tls', label: '🌐 TLS/HTTPS' },
                  { value: 'k8s', label: '☸️ Kubernetes' },
                  { value: 'domain', label: '🏷️ 域名' },
                ]}
              />
              <Select
                style={{ width: 150 }}
                value={filterLevel}
                onChange={setFilterLevel}
                options={[
                  { value: 'all', label: '全部状态' },
                  { value: 'critical', label: '🔴 已过期' },
                  { value: 'urgent', label: '🟠 紧急' },
                  { value: 'warning', label: '🟡 警告' },
                  { value: 'notice', label: '🔵 注意' },
                  { value: 'ok', label: '✅ 正常' },
                ]}
              />
            </Space>
          </Card>
        </Col>

        <Col xs={24} sm={12} md={6}>
          <Card className="status-card" loading={loading}>
            <Statistic
              title="总监控项"
              value={summary?.total || 0}
              prefix={<InfoCircleOutlined />}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} md={6}>
          <Card className="status-card" loading={loading}>
            <Statistic
              title="异常项"
              value={summary?.abnormal || 0}
              valueStyle={{ color: '#cf1322' }}
              prefix={<ExclamationCircleOutlined />}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} md={6}>
          <Card className="status-card" loading={loading}>
            <Statistic
              title="正常项"
              value={(summary?.by_level?.ok || 0)}
              valueStyle={{ color: '#389e0d' }}
              prefix={<CheckCircleOutlined />}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} md={6}>
          <Card className="status-card" loading={loading}>
            <Statistic
              title="需关注"
              value={(summary?.by_level?.critical || 0) + (summary?.by_level?.urgent || 0)}
              valueStyle={{ color: '#d46b08' }}
              prefix={<WarningOutlined />}
            />
          </Card>
        </Col>

        <Col xs={24} lg={12}>
          <Card title="状态分布" loading={loading}>
            <ResponsiveContainer width="100%" height={300}>
              <PieChart>
                <Pie
                  data={pieData}
                  cx="50%"
                  cy="50%"
                  outerRadius={100}
                  dataKey="value"
                  label={({ name, value }) => `${name}: ${value}`}
                >
                  {pieData.map((_, index) => (
                    <Cell key={`cell-${index}`} fill={PIE_COLORS[index % PIE_COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip />
                <Legend />
              </PieChart>
            </ResponsiveContainer>
          </Card>
        </Col>

        <Col xs={24} lg={12}>
          <Card title="分类统计" loading={loading}>
            <ResponsiveContainer width="100%" height={300}>
              <BarChart data={barData}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="name" />
                <YAxis />
                <Tooltip />
                <Legend />
                <Bar dataKey="count" name="数量" fill="#1890ff" />
              </BarChart>
            </ResponsiveContainer>
          </Card>
        </Col>

        <Col span={24}>
          <Card title={`证书列表 (${filteredResults.length} 项)`} loading={loading}>
            <Table
              columns={columns}
              dataSource={filteredResults}
              rowKey={(r) => `${r.category}-${r.name}-${r.target}`}
              pagination={{
                pageSize: 10,
                showSizeChanger: true,
                showQuickJumper: true,
                showTotal: (total) => `共 ${total} 项`,
              }}
              expandable={{
                expandedRowRender: (record) => (
                  <div style={{ padding: '0 24px' }}>
                    {record.error ? (
                      <p style={{ color: '#cf1322' }}>
                        <strong>错误信息:</strong> {record.error}
                      </p>
                    ) : (
                      <>
                        <p>
                          <strong>证书详细信息:</strong>
                        </p>
                        {record.extra && Object.keys(record.extra).length > 0 && (
                          <pre style={{ background: '#f5f5f5', padding: 12, borderRadius: 4 }}>
                            {JSON.stringify(record.extra, null, 2)}
                          </pre>
                        )}
                      </>
                    )}
                  </div>
                ),
              }}
            />
          </Card>
        </Col>
      </Row>

      <Modal
        title="证书详情"
        open={detailVisible}
        onCancel={() => setDetailVisible(false)}
        footer={[
          <Button key="close" onClick={() => setDetailVisible(false)}>
            关闭
          </Button>,
        ]}
        width={700}
      >
        {selectedResult && (
          <div>
            <Descriptions bordered column={2}>
              <Descriptions.Item label="名称" span={2}>
                {selectedResult.name}
              </Descriptions.Item>
              <Descriptions.Item label="分类">
                <Tag>
                  {CategoryMap[selectedResult.category as keyof typeof CategoryMap]?.icon}{' '}
                  {CategoryMap[selectedResult.category as keyof typeof CategoryMap]?.label}
                </Tag>
              </Descriptions.Item>
              <Descriptions.Item label="状态">
                <Tag
                  color={ALERT_LEVEL_MAP[selectedResult.level as keyof typeof ALERT_LEVEL_MAP]?.color}
                >
                  {ALERT_LEVEL_MAP[selectedResult.level as keyof typeof ALERT_LEVEL_MAP]?.emoji}{' '}
                  {ALERT_LEVEL_MAP[selectedResult.level as keyof typeof ALERT_LEVEL_MAP]?.label}
                </Tag>
              </Descriptions.Item>
              <Descriptions.Item label="目标" span={2}>
                {selectedResult.target}
              </Descriptions.Item>
              <Descriptions.Item label="到期日期">
                {selectedResult.expire_at
                  ? dayjs(selectedResult.expire_at).format('YYYY-MM-DD HH:mm:ss')
                  : '-'}
              </Descriptions.Item>
              <Descriptions.Item label="剩余天数">
                {selectedResult.days_remaining !== null ? (
                  <Badge
                    count={`${selectedResult.days_remaining} 天`}
                    style={{
                      backgroundColor:
                        selectedResult.days_remaining <= 0
                          ? '#cf1322'
                          : selectedResult.days_remaining <= 7
                          ? '#d46b08'
                          : selectedResult.days_remaining <= 14
                          ? '#d4b106'
                          : selectedResult.days_remaining <= 30
                          ? '#096dd9'
                          : '#389e0d',
                    }}
                  />
                ) : (
                  '-'
                )}
              </Descriptions.Item>
            </Descriptions>

            {selectedResult.error && (
              <>
                <Divider />
                <div style={{ color: '#cf1322' }}>
                  <strong>检测错误:</strong> {selectedResult.error}
                </div>
              </>
            )}

            {selectedResult.extra && Object.keys(selectedResult.extra).length > 0 && (
              <>
                <Divider />
                <div>
                  <strong>证书详细信息:</strong>
                  <pre
                    style={{
                      background: '#f5f5f5',
                      padding: 16,
                      borderRadius: 4,
                      marginTop: 8,
                      maxHeight: 300,
                      overflow: 'auto',
                    }}
                  >
                    {JSON.stringify(selectedResult.extra, null, 2)}
                  </pre>
                </div>
              </>
            )}
          </div>
        )}
      </Modal>
    </div>
  );
}

export default Dashboard;
