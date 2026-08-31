import * as cdk from 'aws-cdk-lib';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as elasticache from 'aws-cdk-lib/aws-elasticache';
import { Construct } from 'constructs';
import { REDIS_PORT } from '../config/constants';

export interface ElastiCacheStackProps extends cdk.StackProps {
  vpc: ec2.Vpc;
}

export class ElastiCacheStack extends cdk.Stack {
  public readonly securityGroup: ec2.SecurityGroup;
  /** Full redis:// URL — a CloudFormation token, safe to pass as ECS env var. */
  public readonly redisUrl: string;
  /** Raw hostname only, exported as a stack output. */
  public readonly redisEndpoint: string;

  constructor(scope: Construct, id: string, props: ElastiCacheStackProps) {
    super(scope, id, props);

    this.securityGroup = new ec2.SecurityGroup(this, 'RedisSg', {
      vpc: props.vpc,
      description: 'ElastiCache Redis — accepts connections from within the VPC',
      allowAllOutbound: false,
    });

    // Allow every host inside the VPC to reach Redis on port 6379.
    // All ECS tasks run in private subnets of this VPC, so this is effectively
    // service-to-service only; nothing external can reach private subnets.
    this.securityGroup.addIngressRule(
      ec2.Peer.ipv4(props.vpc.vpcCidrBlock),
      ec2.Port.tcp(REDIS_PORT),
      'VPC-internal Redis access',
    );

    const subnetGroup = new elasticache.CfnSubnetGroup(this, 'SubnetGroup', {
      description: 'Scraping platform Redis subnet group',
      subnetIds: props.vpc.privateSubnets.map((s) => s.subnetId),
      cacheSubnetGroupName: 'scraper-redis',
    });

    const cluster = new elasticache.CfnReplicationGroup(this, 'Redis', {
      replicationGroupDescription: 'Scraping Platform Redis',
      cacheNodeType: 'cache.t4g.micro',
      engine: 'redis',
      engineVersion: '7.1',
      numCacheClusters: 1,
      automaticFailoverEnabled: false,
      multiAzEnabled: false,
      cacheSubnetGroupName: subnetGroup.ref,
      securityGroupIds: [this.securityGroup.securityGroupId],
      atRestEncryptionEnabled: true,
      // TLS disabled for intra-VPC simplicity; enable by setting to true
      // and using rediss:// in REDIS_URL if compliance requires it.
      transitEncryptionEnabled: false,
    });

    cluster.addDependency(subnetGroup);

    this.redisEndpoint = cluster.attrPrimaryEndPointAddress;
    this.redisUrl = `redis://${cluster.attrPrimaryEndPointAddress}:${cluster.attrPrimaryEndPointPort}/0`;

    new cdk.CfnOutput(this, 'RedisEndpoint', {
      value: cluster.attrPrimaryEndPointAddress,
      description: 'ElastiCache Redis primary endpoint hostname',
    });

    new cdk.CfnOutput(this, 'RedisUrl', {
      value: this.redisUrl,
      description: 'Full redis:// URL for service REDIS_URL env var',
    });
  }
}
