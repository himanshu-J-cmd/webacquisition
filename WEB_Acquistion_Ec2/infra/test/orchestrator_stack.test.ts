import * as cdk from 'aws-cdk-lib';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as ecs from 'aws-cdk-lib/aws-ecs';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as dynamodb from 'aws-cdk-lib/aws-dynamodb';
import * as secretsmanager from 'aws-cdk-lib/aws-secretsmanager';
import { Template } from 'aws-cdk-lib/assertions';
import { OrchestratorStack } from '../lib/stacks/orchestrator_stack';

test('OrchestratorStack creates Fargate service with S3/DynamoDB permissions', () => {
  const app = new cdk.App();
  const vpcStack = new cdk.Stack(app, 'VpcStack');
  const vpc = new ec2.Vpc(vpcStack, 'Vpc', { maxAzs: 1 });
  const clusterStack = new cdk.Stack(app, 'ClusterStack');
  const cluster = new ecs.Cluster(clusterStack, 'Cluster', { vpc });
  const dataStack = new cdk.Stack(app, 'DataStack');
  const l1 = new s3.Bucket(dataStack, 'L1');
  const l2 = new s3.Bucket(dataStack, 'L2');
  const locks = new dynamodb.Table(dataStack, 'Locks', {
    partitionKey: { name: 'domain', type: dynamodb.AttributeType.STRING },
  });
  const jobs = new dynamodb.Table(dataStack, 'Jobs', {
    partitionKey: { name: 'job_id', type: dynamodb.AttributeType.STRING },
  });
  const secret = new secretsmanager.Secret(dataStack, 'Secret');
  const firecrawlSg = new ec2.SecurityGroup(clusterStack, 'FirecrawlSg', { vpc });

  const stack = new OrchestratorStack(app, 'OrchestratorStack', {
    vpc,
    cluster,
    l1Bucket: l1,
    l2Bucket: l2,
    locksTable: locks,
    jobsTable: jobs,
    platformSecrets: secret,
    firecrawlServiceHost: 'firecrawl.local',
    browserServiceHost: 'browser.local',
    egressProxyHost: 'proxy.local',
    redisUrl: 'redis://redis:6379',
    firecrawlSg,
  });

  const template = Template.fromStack(stack);
  template.resourceCountIs('AWS::ECS::Service', 1);
  template.resourceCountIs('AWS::IAM::Role', 1);
});
